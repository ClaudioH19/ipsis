"""Recuperación y lectura mapeada, sin veto léxico ni certificación por QA."""
from __future__ import annotations

import time
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from ipsis.consulta.errores import MotorNoListo, MotorSaturado
from ipsis.consulta.salida import construir_resultado
from ipsis.nucleo.esquemas import AssistantState, EvidenceSpan, QueryAnalysis, QueryDiagnostic
from ipsis.nucleo.lectura import ContextoLectura, CopiaFuente
from ipsis.nucleo.documentos import ReferenciaFuente
from ipsis.nucleo.traza import ejecutar_modelo_con_traza, recuperar_con_traza, traza_actual
from ipsis.consulta.v2.resultados import inicio_extracto, preparar_resultados
from ipsis.consulta.v2.reranking import preparar_vistas, puntuar_progresivo
from ipsis.consulta.v2.paginacion import RankingsTemporales

LINEA_CLAVE_FUENTES = 3  # cuántas fuentes publicadas reciben línea clave
LINEA_CLAVE_MS_POR_LINEA = 25  # costo medido de codificar una línea (multilingual-e5-small, 6 núcleos)


@dataclass
class _Consulta:
    pregunta: str
    inicio: float = field(default_factory=time.perf_counter)
    variantes: list[str] = field(default_factory=list)
    palabras: list[Any] = field(default_factory=list)  # las que dicen de qué se habla, para explicar cada fuente (ADR 0021)
    heredado: str = ""  # lo que una pregunta de seguimiento recibió del tema en curso (ADR 0019)
    candidatos: list[Any] = field(default_factory=list)
    pasajes: list[tuple[Any, str]] = field(default_factory=list)
    lecturas: list[Any] = field(default_factory=list)
    contextos_lectura: list[ContextoLectura] = field(default_factory=list)
    destacados: dict[str, list[dict]] = field(default_factory=dict)
    evidencias: list[EvidenceSpan] = field(default_factory=list)
    diagnostico: dict = field(default_factory=lambda: {"etapas": {}, "advertencias": []})

    def estado(self):
        return {"pregunta": self.pregunta, "variantes": list(self.variantes),
                "candidatos": [c.model_dump(mode="json") for c in self.candidatos],
                "pasajes": [{"chunk_id": c.chunk.chunk_id, "texto": t} for c, t in self.pasajes],
                "evidencias": [e.model_dump(mode="json") for e in self.evidencias],
                "lecturas": [l.model_dump(mode="json") for l in self.lecturas],
                "contextos_lectura": [c.model_dump(mode="json") for c in self.contextos_lectura],
                "destacados": deepcopy(self.destacados),
                "diagnostico": deepcopy(self.diagnostico)}


@dataclass(frozen=True)
class _Charla:
    id: str
    heredar: bool = True


class MotorV2:
    """Recupera, ordena y publica fuentes literales (ADR 0010 y 0012)."""

    pipeline = "v2"
    etapas_efectivas = ("cortesia", "preparacion", "recuperacion", "contexto", "reranking", "lectura", "evidencia", "redaccion")
    abstencion_calibrada = False

    def __init__(self, *, retriever=None, verificador=None, idioma=None, perfil=None, plantillas=None,
                 control_admision=None, top_k=None, opciones=None, reranker=None, lector=None,
                 buscador_media=None, opciones_media=None, sinonimos=None, memoria=None):
        if top_k is not None and top_k < 1:
            raise ValueError("top_k debe ser positivo")
        self.retriever, self.verificador = retriever, verificador
        self.idioma, self.perfil_instalacion = idioma, perfil
        self.plantillas = plantillas or {}
        self.control_admision = control_admision
        from ipsis.configuracion.esquemas import PipelineV2Config

        self.opciones = PipelineV2Config.model_validate(opciones or {}).model_dump()
        self.top_k = self.opciones["resultados_n"] if top_k is None else top_k
        self.reranker, self.lector = reranker, lector
        self.sinonimos = sinonimos  # DiccionarioCorpus: los diccionarios del idioma, recortados a este índice (ADR 0017)
        # MemoriaConversacion (ADR 0019). ``None``: cada pregunta se busca sola y el contrato no cambia.
        self.memoria = memoria
        # Carril multimedia (fichas de media/): opcional y siempre después de publicar las fuentes de documentos.
        self.buscador_media = buscador_media
        self.opciones_media = {"presupuesto_ms": 150, **(opciones_media or {})}
        self.backend = type(retriever).__name__
        self.metadatos_auditoria = {}
        self._selector_linea = None  # ADR 0013: se crea al primer uso, con el codificador del recuperador
        self._rankings = RankingsTemporales()

    def _validar_listo(self):
        if self.retriever is None or self.verificador is None:
            raise MotorNoListo("motor v2 sin componentes configurados")

    def calentar(self):
        self._validar_listo()
        self.retriever.calentar()
        for modelo in (self.reranker, self.lector):
            if modelo is not None:
                modelo.calentar()

    def cerrar(self):
        self._rankings.limpiar()
        cerrar = getattr(self.retriever, "cerrar", None)
        if callable(cerrar):
            cerrar()

    def n_chunks(self):
        self._validar_listo()
        return self.retriever.n_chunks()

    def inventario_entidades(self):
        self._validar_listo()
        return self.retriever.inventario_entidades()

    @property
    def lector_documentos(self):
        """Lectura literal de los documentos del índice (ADR 0015); ``None`` si el índice no guarda su texto."""
        self._validar_listo()
        return getattr(self.retriever, "lector_documentos", None)

    @property
    def imagenes_documentos(self):
        """Las imágenes de los documentos del índice (ADR 0016); ``None`` si no se guardaron."""
        self._validar_listo()
        return getattr(self.retriever, "imagenes", None)

    def respuesta_conversacional(self, categoria, pregunta=""):
        respuestas = self.plantillas.get("conversacional", {}).get("respuestas", {})
        valor = respuestas.get(categoria, "")
        return valor if isinstance(valor, str) else next(iter(valor), "")

    @contextmanager
    def _etapa(self, nombre, ctx):
        from ipsis.nucleo.progreso import informar

        informar(nombre)
        traza = traza_actual()
        evento = traza.agregar("etapa", nombre=nombre, estado="iniciada", entrada=ctx.estado()) if traza else None
        inicio = time.perf_counter()
        try:
            yield
        except Exception as exc:
            if evento is not None:
                evento.update(estado="error", error=type(exc).__name__)
            raise
        else:
            if evento is not None:
                evento["estado"] = "completada"
        finally:
            ms = int((time.perf_counter() - inicio) * 1000)
            ctx.diagnostico["etapas"][f"{nombre}_ms"] = ms
            if evento is not None:
                evento.update(duracion_ms=ms, salida=ctx.estado())

    def consultar(self, pregunta, id_sesion):
        return self.consultar_con_presupuesto(pregunta, id_sesion)

    def consultar_con_presupuesto(self, pregunta, id_sesion, deadline_ms=None, *, conversacion=None, heredar=True,
                                  fuente_abierta=None):
        """``conversacion``: la que emitió la respuesta anterior. ``heredar=False``: buscar la pregunta sola.
        ``fuente_abierta``: el ``chunk_id`` que la persona abrió de lo último que se le mostró."""
        inicio = time.perf_counter()
        return self._admitir(lambda: self._consultar(pregunta, id_sesion, inicio, deadline_ms, conversacion, heredar,
                                                     fuente_abierta))

    def _limite(self, inicio, deadline_ms=None):
        return inicio + max(0, self._presupuesto(deadline_ms) - 150) / 1000

    def _presupuesto(self, deadline_ms=None):
        presupuesto = self.opciones["presupuesto_consulta_ms"]
        if deadline_ms is not None:
            if deadline_ms < 1:
                raise ValueError("deadline_ms debe ser positivo")
            presupuesto = min(presupuesto, deadline_ms)
        return presupuesto

    def _rerank(self, ctx, limite):
        ctx.candidatos, ctx.diagnostico["reranking_progresivo"] = puntuar_progresivo(
            ctx.candidatos, ctx.pregunta, self.reranker, self.opciones, limite=limite,
            reloj=time.perf_counter,
            estimado_ms=ctx.diagnostico.get("reranking_progresivo", {}).get("estimado_ms_por_pasaje"))
        ctx.diagnostico["rerank"] = [{"chunk_id": c.chunk.chunk_id, "score": c.score}
            for c in ctx.candidatos if c.signals.reranker_score is not None]


    def continuar(self, pregunta, id_sesion, cursor, deadline_ms=None, *, conversacion=None):
        inicio = time.perf_counter()
        limite = self._limite(inicio, deadline_ms)

        def preparar(ctx, restantes):
            ctx.inicio = inicio
            ctx.diagnostico["etapas"] = {}
            ctx.candidatos = [c for c, _ in restantes]
            textos = {c.chunk.chunk_id: t for c, t in restantes}
            if self.reranker is not None and any(c.signals.reranker_score is None for c in ctx.candidatos):
                with self._etapa("reranking", ctx):
                    self._rerank(ctx, limite)
            else:
                self._rerank(ctx, limite)  # Actualizar contadores; no ejecuta modelos.
            return [(c, textos[c.chunk.chunk_id]) for c in ctx.candidatos]

        def publicar():
            ctx, elegidos, eventos, offset, siguiente, reutilizada = self._rankings.obtener(
                pregunta, id_sesion, cursor, preparar=preparar)
            ctx.inicio = inicio
            if reutilizada:
                ctx.diagnostico["etapas"] = {}
                d = ctx.diagnostico["reranking_progresivo"]
                d["puntuados_al_crear_pagina"] = d["puntuados_esta_pagina"]
                d["puntuados_esta_pagina"], d["lotes"] = 0, []
            ctx.diagnostico["paginacion"] = {"offset": offset, "ranking_reutilizado": True,
                "pagina_reutilizada": reutilizada, "modo": "progresivo"}
            ctx.diagnostico["presupuestos"]["presupuesto_aplicado_ms"] = self._presupuesto(deadline_ms)
            resultado = self._publicar(ctx, elegidos, eventos)
            self._anadir_linea_clave(resultado, pregunta, limite)
            if self.memoria is not None:  # más fuentes de la misma pregunta: no avanza la conversación
                self.memoria.anotar_fuentes(conversacion, pregunta, [e.chunk_id for e in resultado.evidencias])
            return self._con_cursor(resultado, siguiente if resultado.evidencias else None)
        return self._admitir(publicar)

    @staticmethod
    def _con_cursor(resultado, siguiente):
        resultado.contrato_http.update(continuation=siguiente, has_more=siguiente is not None)
        resultado.diagnostico["contrato_http"] = resultado.contrato_http
        return resultado

    def _admitir(self, ejecutar):
        self._validar_listo()
        traza = traza_actual()
        if traza is not None:
            traza.agregar("consulta", pipeline=self.pipeline, entorno=self.metadatos_auditoria)
        admitido = self.control_admision is None or self.control_admision.intentar_admitir()
        if traza is not None:
            traza.agregar("admision", estado="admitida" if admitido else "rechazada")
        if not admitido:
            raise MotorSaturado("límite de concurrencia alcanzado")
        try:
            return ejecutar()
        finally:
            if self.control_admision is not None:
                self.control_admision.liberar()

    def _consultar(self, pregunta, id_sesion, inicio, deadline_ms, conversacion=None, heredar=True, fuente_abierta=None):
        ctx = _Consulta(pregunta=pregunta, inicio=inicio)
        from ipsis.lenguaje.voz import categoria_cortesia, respuesta_fija, voz_del_widget

        with self._etapa("cortesia", ctx):
            ayuda = respuesta_fija(pregunta, getattr(self.idioma, "codigo", "en"))
            categoria = None if ayuda else categoria_cortesia(pregunta, self.plantillas)
        if categoria or ayuda:
            from ipsis.consulta.variantes import elegir

            if categoria:
                banco = voz_del_widget(getattr(self.idioma, "codigo", "en"))["messages"]
                mensaje = elegir(categoria, banco[categoria], pregunta)
            else:
                categoria, mensaje = "help", ayuda
            return construir_resultado(
                estado=AssistantState.CONVERSACIONAL, motivo=f"conversacional:{categoria}",
                mensaje=mensaje,
                confianza={"top1": 0.0, "margen": 0.0, "acuerdo_bm25": None},
                latencia_ms=round((time.perf_counter() - inicio) * 1000),
                plan="conversacional", diagnostico=ctx.diagnostico,
            )
        limite = self._limite(inicio, deadline_ms)
        division = self._dividir(pregunta)
        charla = self._empezar_mensaje(pregunta, conversacion, heredar, fuente_abierta)
        try:
            if division is not None and division.multiple:
                resultado = self._consultar_multiple(pregunta, id_sesion, inicio, limite, deadline_ms, division, charla)
            else:
                resultado = self._consultar_una(pregunta, id_sesion, ctx, limite, deadline_ms, charla)
        except Exception:
            if charla is not None:
                self.memoria.deshacer(charla.id)  # un error no cambia el tema
            raise
        if charla is not None:
            resultado.contrato_http["conversacion"] = charla.id
        return resultado

    def _empezar_mensaje(self, pregunta, conversacion, heredar, fuente_abierta):
        """La conversación de este mensaje, o ``None`` sin memoria."""
        if self.memoria is None or self.idioma is None:
            return None
        if not heredar:
            self.memoria.deshacer(conversacion, pregunta)  # la persona quitó lo heredado de esa misma pregunta
        vocabulario = self._vocabulario(fuente_abierta) if self.memoria.se_mostro(conversacion, fuente_abierta) else None
        charla = _Charla(self.memoria.empezar(conversacion, pregunta), heredar)
        if vocabulario:
            self.memoria.recordar_evidencia(charla.id, vocabulario)
        return charla

    def _vocabulario(self, chunk_id):
        """Las raíces de una fuente del índice, para reconocer un seguimiento sobre ella; nunca se suman a la búsqueda."""
        from ipsis.lenguaje.texto import terminos

        fuente = (getattr(self.retriever, "padres", None) or {}).get(chunk_id)
        return set(terminos(fuente.texto_fuente, self.idioma)) if fuente is not None else set()

    def _anadir_conversacion(self, resultado, ctx, pregunta, charla):
        """Lo heredado siempre se publica: quien pregunta ve qué más se buscó."""
        if charla is None:
            return
        if ctx.heredado:
            resultado.contrato_http["heredado"] = ctx.heredado
        self.memoria.anotar_fuentes(charla.id, pregunta, [e.chunk_id for e in resultado.evidencias])

    def _consultar_una(self, pregunta, id_sesion, ctx, limite, deadline_ms, charla):
        self._presupuestar(ctx, deadline_ms)
        todos, eventos = self._recuperar_parte(pregunta, ctx, limite, charla)
        # Las ventanas se fijan una vez. Solo el orden aún no publicado puede cambiar.
        cursor = self._rankings.guardar(pregunta, id_sesion, ctx, todos, eventos, self.top_k)
        ctx.diagnostico["paginacion"] = {"offset": 0, "ranking_reutilizado": False, "modo": "progresivo"}
        resultado = self._publicar(ctx, todos[:self.top_k], eventos)
        self._anadir_multimedia(resultado, ctx, limite)
        self._anadir_forma(resultado, ctx)
        self._anadir_linea_clave(resultado, pregunta, limite)
        self._anadir_conversacion(resultado, ctx, pregunta, charla)
        return self._con_cursor(resultado, cursor if resultado.evidencias else None)

    def _presupuestar(self, ctx, deadline_ms):
        ctx.diagnostico["presupuestos"] = dict(self.opciones)
        ctx.diagnostico["presupuestos"]["presupuesto_aplicado_ms"] = self._presupuesto(deadline_ms)

    def _recuperar_parte(self, pregunta, ctx, limite, charla=None):
        """Preparación, recuperación, contexto, reranking y lectura de **una** pregunta.

        Devuelve ``(todos, eventos)``: el ranking completo con sus ventanas de resultado. Lo comparten la consulta de una
        sola pregunta y cada pregunta de un mensaje con varias (``_consultar_multiple``)."""
        with self._etapa("preparacion", ctx):
            ctx.variantes = [" ".join(pregunta.split())]
            corregida = pregunta
            if self.idioma is not None and self.opciones.get("corregir_erratas", True):
                from ipsis.lenguaje.ortografia import correcciones, corregir

                cambios = correcciones(pregunta, self.idioma, self.retriever.estadisticas_lexico())
                if cambios:
                    ctx.diagnostico["ortografia"] = cambios
                    corregida = " ".join(corregir(pregunta, cambios).split())
                    if corregida != ctx.variantes[0]:
                        ctx.variantes.append(corregida)
            if charla is not None:
                resolucion = self.memoria.resolver(corregida, charla.id, self.idioma, self.retriever.estadisticas_lexico(),
                                                   heredar=charla.heredar, escrita=pregunta,
                                                   documentos_con=getattr(self.retriever, "documentos_con", None))
                ctx.diagnostico["conversacion"] = {"accion": resolucion.accion, "tema": resolucion.tema,
                                                   "heredado": resolucion.heredado}
                if resolucion.seguimiento:
                    # Se busca con lo heredado y también sola; el reranker lee la que dice de qué se habla.
                    ctx.heredado = resolucion.heredado
                    ctx.variantes.insert(0, resolucion.pregunta)
                    ctx.pregunta = resolucion.pregunta
            expansiones = {v: self._sinonimos(v) for v in ctx.variantes}
            if formas := {p: fs for e in expansiones.values() for p, fs in e.formas.items()}:
                ctx.diagnostico["sinonimos"] = formas
            from ipsis.consulta.v2.coincidencias import palabras_de

            ctx.palabras = palabras_de(ctx.pregunta if ctx.heredado else corregida, self.idioma, formas, corregida)
        with self._etapa("recuperacion", ctx):
            total = self.opciones["recuperar_n"]
            ctx.variantes = ctx.variantes[:total]
            origenes = [*(["seguimiento"] if ctx.heredado else []), "principal", "ortografia"]
            conjuntos = []
            for i, variante in enumerate(ctx.variantes):
                cuota = total // len(ctx.variantes) + (i < total % len(ctx.variantes))
                # El vector denso lee la pregunta como se escribió (sin corregir) y, en la de seguimiento, con lo heredado.
                consulta = QueryAnalysis(pregunta_original=variante if origenes[i] == "seguimiento" else pregunta,
                                        pregunta_normalizada=ctx.variantes[0],
                                        contexto={"pregunta_recuperacion": variante,
                                                  "sinonimos": expansiones[variante].pesos})
                conjuntos.append(recuperar_con_traza(self.retriever, consulta, cuota,
                                                    origen=origenes[i]))
            # Una variante ortográfica no suma votos a un mismo chunk. Se intercala
            # el ranking de las variantes sin modificar los scores de cada búsqueda.
            vistos = set()
            for rango in range(max((len(cs) for cs in conjuntos), default=0)):
                for candidatos in conjuntos:
                    if rango < len(candidatos):
                        c = candidatos[rango]
                        if c.chunk.chunk_id not in vistos:
                            ctx.candidatos.append(c)
                            vistos.add(c.chunk.chunk_id)
            ctx.diagnostico["candidatos"] = [{"chunk_id": c.chunk.chunk_id, "score": c.score,
                "signals": c.signals.model_dump(mode="json"), "inicio": c.chunk.texto_fuente[:90]}
                for c in ctx.candidatos]
        originales = list(ctx.candidatos)
        with self._etapa("contexto", ctx):
            ampliar = getattr(self.retriever, "ampliar_contextos", None)
            if ampliar is not None:
                ctx.candidatos, ctx.diagnostico["expansiones"] = ampliar(
                    ctx.candidatos, self.opciones.get("max_caracteres_contexto", 12000))
        ctx.candidatos = preparar_vistas(originales, ctx.candidatos)
        with self._etapa("reranking", ctx):
            unicos, claves, duplicados = [], {}, {}
            for candidato in ctx.candidatos:
                ch = candidato.chunk
                clave = (ch.doc_id, ch.version, tuple(ch.seccion_path), ch.texto_fuente)
                if clave in claves:
                    duplicados.setdefault(claves[clave], []).append(ch.chunk_id)
                else:
                    claves[clave] = ch.chunk_id
                    unicos.append(candidato)
            ctx.candidatos = unicos
            if duplicados:
                ctx.diagnostico["duplicados"] = duplicados
            self._rerank(ctx, limite)
        with self._etapa("lectura", ctx):
            limite_contexto = self.opciones.get("max_caracteres_contexto", 12000)
            # Light no tiene lector, pero sí debe mostrar resultados recuperados.
            n = max(self.top_k, self.opciones["leer_m"] if self.lector is not None else 0)
            ctx.pasajes = [(c, c.chunk.texto_fuente[:limite_contexto]) for c in ctx.candidatos[:n] if c.chunk.texto_fuente.strip()]
            for candidato, texto in ctx.pasajes:
                ch = candidato.chunk
                preparado = ch.metadata.get("contexto_lectura")
                if preparado is not None:
                    contexto = ContextoLectura.model_validate(preparado)
                else:
                    contexto = ContextoLectura(texto=ch.texto_fuente, copias=[CopiaFuente(
                        inicio=0, fin=len(ch.texto_fuente), referencia=ReferenciaFuente(
                            element_id=ch.metadata.get("element_id", ch.chunk_id),
                            offset_inicio=ch.offset_inicio, offset_fin=ch.offset_fin,
                            localizador="texto_extraido"))])
                ctx.contextos_lectura.append(contexto.recortar(limite_contexto))
            ctx.diagnostico["senales"] = {"contextos": [{"chunk_id": c.chunk.chunk_id,
                "caracteres_fuente": len(c.chunk.texto_fuente), "caracteres_leidos": len(t),
                "truncado": len(t) < len(c.chunk.texto_fuente),
                "formato_lectura": "campos-1" if c.chunk.metadata.get("contexto_lectura") else "literal",
                "caracteres_modelo": len(ctx.contextos_lectura[i].texto),
                "lectura_truncada": len(ctx.contextos_lectura[i].texto) < len(
                    c.chunk.metadata.get("contexto_lectura", {}).get("texto", c.chunk.texto_fuente)),
                "supuestos": ctx.contextos_lectura[i].supuestos} for i, (c, t) in enumerate(ctx.pasajes)]}
            if any(c["truncado"] or c["lectura_truncada"] for c in ctx.diagnostico["senales"]["contextos"]):
                ctx.diagnostico["advertencias"].append("contexto truncado por presupuesto de caracteres")
            if self.lector is not None and ctx.pasajes and time.perf_counter() < limite:
                ctx.lecturas = ejecutar_modelo_con_traza("lector", pregunta,
                    [c.texto for c in ctx.contextos_lectura[:self.opciones["leer_m"]]], self.lector.leer)
                n_leidos = min(len(ctx.pasajes), self.opciones["leer_m"])
                if len(ctx.lecturas) != n_leidos or {l.indice_pasaje for l in ctx.lecturas} != set(range(n_leidos)):
                    raise ValueError("lector no devolvió una lectura por pasaje")
                for lec in ctx.lecturas:
                    texto = ctx.contextos_lectura[lec.indice_pasaje].texto
                    if not (0 <= lec.inicio <= lec.fin <= len(texto)) or texto[lec.inicio:lec.fin] != lec.texto:
                        raise ValueError("lector devolvió texto u offsets ajenos a su contexto")
                ctx.diagnostico["lecturas"] = [{"chunk_id": ctx.pasajes[l.indice_pasaje][0].chunk.chunk_id,
                    "texto": l.texto, "prob_respuesta": l.prob_respuesta, "s_qa": l.s_qa,
                    "referencias": ctx.contextos_lectura[l.indice_pasaje].referencias_span(l.inicio, l.fin),
                    "uso": "destacado_no_confianza_de_respuesta"} for l in ctx.lecturas]
            elif self.lector is not None and ctx.pasajes:
                ctx.diagnostico["advertencias"].append("lector optativo omitido por presupuesto")
        return preparar_resultados(
            ctx.candidatos, self.retriever, limite=self.opciones["max_caracteres_resultado"],
            vecinos=self.opciones["vecinos_contexto"], cantidad=len(ctx.candidatos))

    def _sinonimos(self, pregunta):
        """Palabras de los documentos que BM25 busca además de las de la pregunta; no cambian el vector denso."""
        from ipsis.lenguaje.sinonimos import Expansion, expandir

        if self.idioma is None or not self.opciones["expandir_sinonimos"]:
            return Expansion()
        return expandir(pregunta, self.idioma, self.retriever.estadisticas_lexico(), self.sinonimos)

    def _dividir(self, pregunta):
        """Las preguntas del mensaje (``Division``), o ``None`` si ``v2.multi_question`` está apagado (ADR 0014)."""
        cfg = self.opciones["varias_preguntas"]
        if not cfg["activo"]:
            return None
        from ipsis.lenguaje.subpreguntas import dividir

        return dividir(pregunta, self.idioma, maximo=cfg["max_preguntas"], unir=cfg["cortar_por_interrogativas"])

    def _consultar_multiple(self, pregunta, id_sesion, inicio, limite, deadline_ms, division, charla=None):
        """Un mensaje con varias preguntas: cada una se busca por separado y se publica en su propio grupo.

        Cada pregunta recorre el mismo camino que una consulta sola (``_recuperar_parte``) y guarda su ranking en
        ``RankingsTemporales`` **bajo su propio texto**: el cursor de un grupo sigue una pregunta ordinaria, así que
        ``continuar`` funciona sin saber nada de grupos. El tiempo se reparte en partes iguales; lo que una pregunta no
        gasta lo aprovechan las siguientes (los plazos son absolutos).
        """
        por_pregunta = self.opciones["varias_preguntas"]["resultados_por_pregunta"]
        total = len(division.partes)
        resultados = []
        for i, parte in enumerate(division.partes):
            ctx = _Consulta(pregunta=parte, inicio=inicio)
            self._presupuestar(ctx, deadline_ms)
            todos, eventos = self._recuperar_parte(parte, ctx, inicio + (limite - inicio) * (i + 1) / total, charla)
            cursor = self._rankings.guardar(parte, id_sesion, ctx, todos, eventos, por_pregunta)
            ctx.diagnostico["paginacion"] = {"offset": 0, "ranking_reutilizado": False, "modo": "progresivo",
                                             "pregunta": i + 1}
            resultado = self._publicar(ctx, todos[:por_pregunta], eventos)
            self._anadir_multimedia(resultado, ctx, limite)
            self._anadir_forma(resultado, ctx)
            self._anadir_linea_clave(resultado, parte, limite)
            self._anadir_conversacion(resultado, ctx, parte, charla)
            resultados.append(self._con_cursor(resultado, cursor if resultado.evidencias else None))
        return self._unir_resultados(inicio, division, resultados)

    def _unir_resultados(self, inicio, division, resultados):
        """Un solo resultado para el mensaje: los grupos en ``grupos_preguntas`` y, para quien no los entienda,
        las fuentes en orden de grupo en ``fragmentos`` (cada una con su ``indice_pregunta``)."""
        from ipsis.recursos.mensajes import t

        perfil = self.perfil_instalacion
        interfaz = getattr(self.idioma, "interfaz", None) or {}
        total = len(resultados)
        grupos, fragmentos, evidencias, advertencias, etapas, preguntas = [], [], [], [], {}, []
        bloques = []
        for i, (parte, resultado) in enumerate(zip(division.partes, resultados), start=1):
            contrato = resultado.contrato_http
            for fragmento in contrato["fragmentos"]:
                fragmento["indice_pregunta"] = i
            grupo = {"indice": i, "pregunta": parte, "estado": contrato["estado"],
                     "fragmentos": contrato["fragmentos"], "continuation": contrato.get("continuation"),
                     "has_more": bool(contrato.get("has_more"))}
            for clave in ("forma_resultados", "multimedia", "heredado"):
                if contrato.get(clave):
                    grupo[clave] = contrato[clave]
            grupos.append(grupo)
            fragmentos.extend(contrato["fragmentos"])
            evidencias.extend(resultado.evidencias)
            bloques.append({"tipo": "mensaje", "texto": f"{i}. {parte}"})
            if resultado.evidencias:
                bloques.extend(b for b in contrato["bloques"] if b["tipo"] == "pasaje")
            else:
                bloques.append({"tipo": "mensaje", "texto": interfaz.get("multi_group_empty") or t("app.search_empty")})
            diagnostico = resultado.diagnostico
            advertencias.extend(a for a in diagnostico.get("advertencias", []) if a not in advertencias)
            for etapa, ms in diagnostico.get("etapas", {}).items():
                etapas[etapa] = etapas.get(etapa, 0) + ms
            preguntas.append({"indice": i, "pregunta": parte, "regla": diagnostico.get("regla"),
                              "etapas": diagnostico.get("etapas", {}), "candidatos": len(diagnostico.get("candidatos", [])),
                              "paginacion": diagnostico.get("paginacion"),
                              "reranking_progresivo": diagnostico.get("reranking_progresivo"),
                              "forma_resultados": diagnostico.get("forma_resultados"),
                              "ortografia": diagnostico.get("ortografia"),
                              "sinonimos": diagnostico.get("sinonimos"), "conversacion": diagnostico.get("conversacion"),
                              "advertencias": diagnostico.get("advertencias", [])})
        if division.omitidas:
            aviso = interfaz.get("multi_unsearched")
            advertencias.append(f"{len(division.omitidas)} preguntas sin buscar (tope de {total})")
            bloques.append({"tipo": "mensaje", "texto": ((aviso.format(n=total) + " ") if aviso else "") +
                            " ".join(division.omitidas)})
        if evidencias:
            estado, regla = AssistantState.RELACIONADO, "recuperado"
            intro = interfaz.get("multi_sources")
            bloques.insert(0, {"tipo": "mensaje", "texto": intro.format(n=total) if intro
                               else t("app.ranked_sources", n=len(evidencias))})
        else:
            estado, regla = AssistantState.SIN_RESPUESTA, "sin_evidencia"
            bloques = [{"tipo": "mensaje", "texto": interfaz.get("search_empty") or t("app.search_empty")}]
        mensaje = "\n\n".join(b["texto"] + (f" {b['cita']}." if b.get("cita") else "") for b in bloques)
        detalle = QueryDiagnostic(
            backend=self.backend, pipeline=self.pipeline, perfil=perfil.perfil if perfil else None,
            etapas=etapas, advertencias=advertencias, regla=regla, evidencias=evidencias, preguntas=preguntas,
            presupuestos=resultados[0].diagnostico.get("presupuestos", {}),
            paginacion={"modo": "por_pregunta", "preguntas": total,
                        "resultados_por_pregunta": self.opciones["varias_preguntas"]["resultados_por_pregunta"]},
            decision={"seleccion_pasajes": "ranking_por_pregunta", "qa_desplaza_pasajes": False,
                      "confianza_respuesta_calculada": False, "modo": "fuentes_ordenadas"},
        ).model_dump(mode="python")
        final = construir_resultado(
            estado=estado, motivo=regla, mensaje=mensaje,
            confianza={"top1": 0.0, "margen": 0.0, "acuerdo_bm25": None},
            latencia_ms=int((time.perf_counter() - inicio) * 1000),
            plan="zona_gris" if evidencias else "sin_respuesta", diagnostico=detalle, evidencias=evidencias,
            fragmentos_http=fragmentos, bloques=bloques, modo_respuesta="fuentes_ordenadas")
        final.contrato_http["grupos_preguntas"] = grupos
        if division.omitidas:
            final.contrato_http["preguntas_sin_buscar"] = list(division.omitidas)
        return self._con_cursor(final, None)  # la continuación es de cada grupo, no del mensaje

    def _falta_decir_el_caso(self, pregunta, fragmento, menciona):
        """Si la fuente distingue casos de lo que se pregunta y no se dijo cuál (``ipsis/consulta/v2/casos.py``). Dice dónde está
        cada uno y, si están cerca, el extracto retrocede al primero para que se vean juntos."""
        from ipsis.consulta.v2.casos import EXTRACTO, caso_por_decir, casos_a_la_vista

        base, desde = fragmento["offset_inicio"], fragmento["offset_coincidencia_inicio"]
        actual = fragmento.get("offset_extracto_inicio") or desde
        hallado = caso_por_decir(fragmento["texto"], pregunta, actual - base, self.idioma, menciona)
        if hallado is None:
            return False
        if desde < base + hallado.desde < actual:
            fragmento["offset_extracto_inicio"] = base + hallado.desde
        elif base + hallado.desde <= desde:
            fragmento.pop("offset_extracto_inicio", None)
        hasta, ahora = fragmento["offset_coincidencia_fin"], fragmento.get("offset_extracto_inicio") or desde
        visible = (desde, hasta) if hasta - desde <= EXTRACTO else (ahora, min(hasta, ahora + EXTRACTO))
        tablas = [(b["offset_start"] - base, b["offset_end"] - base) for b in fragmento.get("bloques_fuente") or [] if b["kind"] == "table"]
        casos = casos_a_la_vista(fragmento["texto"], hallado.casos, (visible[0] - base, visible[1] - base), tablas)
        if casos:
            fragmento["casos"] = [{clave: base + lugar for clave, lugar in c.items()} for c in casos]
        return True

    def _anadir_forma(self, resultado, ctx):
        """Describe la forma de la primera página (``forma_resultados``) para que el widget elija mensaje y disposición.

        Solo si ``v2.presentation.enabled``; apagada no deja ninguna clave. No cambia qué se publica ni su orden
        (ADR 0001, ``ipsis/consulta/v2/forma.py``); solo, a veces, dónde empieza el extracto de la primera fuente. Solo en
        la primera página: ``continuar`` no la llama."""
        presentacion = self.opciones["presentacion"]
        if not presentacion["activo"] or not resultado.evidencias:
            return
        from ipsis.consulta.v2.casos import habla_sin_precisar
        from ipsis.consulta.v2.coincidencias import menciona
        from ipsis.consulta.v2.forma import forma_de_pagina, margen, margen_claro_efectivo, relacion
        from ipsis.lenguaje.lexico_base import plano

        def dice(nombre):
            return menciona(ctx.palabras, ctx.pregunta, nombre, self.idioma)

        def habla_de(nombre):
            return habla_sin_precisar(ctx.pregunta, nombre, self.idioma)

        fragmentos = resultado.contrato_http["fragmentos"]
        rutas = {e.chunk_id: list(e.seccion_path) for e in resultado.evidencias}
        fuentes = [{"score": f["score"], "tipo_puntaje": f["tipo_puntaje"], "doc_id": f["doc_id"],
                    "alcance": f["alcance"], "seccion_path": rutas.get(f["chunk_id"], [])} for f in fragmentos]
        perfil = self.perfil_instalacion.perfil if self.perfil_instalacion else None
        partes = frozenset(plano(p) for p in getattr(self.idioma, "partes_documento", ()))
        forma = forma_de_pagina(fuentes, activo=True, margen_claro=margen_claro_efectivo(presentacion, perfil),
                                partes_documento=partes, menciona=dice, habla_de=habla_de,
                                casos_en_la_primera=self._falta_decir_el_caso(ctx.pregunta, fragmentos[0], dice))
        resultado.contrato_http["forma_resultados"] = forma
        resultado.diagnostico["forma_resultados"] = {"forma": forma, "margen": margen(fuentes),
                                                      "relacion": relacion(fuentes, partes, habla_de)}

    def _anadir_linea_clave(self, resultado, pregunta, limite):
        """Marca en las primeras fuentes la línea más cercana a la pregunta (``linea_clave``, ADR 0013).

        Solo con ``v2.presentation.key_line``. Corre después de publicar y sin cambiar qué se publica ni su orden: cada
        fuente gana un campo opcional con offsets del documento. Si no queda presupuesto, las fuentes restantes se
        quedan sin línea y se avisa; una falla del codificador nunca tumba la consulta."""
        presentacion = self.opciones["presentacion"]
        if not presentacion["linea_clave"] or not resultado.evidencias:
            return
        codificador = getattr(self.retriever, "codificador", None)
        vector_consulta = getattr(self.retriever, "vector_consulta", None)
        if codificador is None or vector_consulta is None:
            return
        from ipsis.consulta.v2.linea_clave import SelectorLineaClave

        if self._selector_linea is None or self._selector_linea.codificador is not codificador:
            self._selector_linea = SelectorLineaClave(codificador)
        inicio = time.perf_counter()
        fragmentos = resultado.contrato_http["fragmentos"]
        marcadas = omitidas = 0
        try:
            vector = vector_consulta(" ".join(pregunta.split()))
            for evidencia, fragmento in list(zip(resultado.evidencias, fragmentos, strict=True))[:LINEA_CLAVE_FUENTES]:
                nuevas = self._selector_linea.lineas_nuevas(evidencia.texto)
                # Con todas las líneas en caché el costo es de milisegundos y no compite con el reranker por el tiempo.
                if nuevas and time.perf_counter() + nuevas * LINEA_CLAVE_MS_POR_LINEA / 1000 > limite:
                    omitidas += 1
                    continue
                seleccion = self._selector_linea.seleccionar(
                    vector, evidencia.texto, base=evidencia.offset_inicio, margen=presentacion["margen_linea_clave"])
                if seleccion is not None:
                    fragmento["linea_clave"] = seleccion
                    marcadas += 1
        except Exception as error:  # noqa: BLE001 -- la línea clave es opcional
            resultado.diagnostico.setdefault("advertencias", []).append(f"línea clave falló: {type(error).__name__}")
            return
        if omitidas:
            resultado.diagnostico.setdefault("advertencias", []).append("línea clave omitida por presupuesto")
        resultado.diagnostico["linea_clave"] = {"marcadas": marcadas, "omitidas_por_presupuesto": omitidas,
                                                "ms": round((time.perf_counter() - inicio) * 1000, 1)}

    def _anadir_multimedia(self, resultado, ctx, limite):
        """Busca fichas multimedia para la pregunta y las deja en el contrato interno (``multimedia``).

        Corre después de publicar las fuentes y sin cambiarlas; si no queda presupuesto se omite y se avisa. Solo
        en la primera página: ``continuar`` no la llama."""
        if self.buscador_media is None:
            return
        presupuesto_s = self.opciones_media["presupuesto_ms"] / 1000
        if limite - time.perf_counter() < presupuesto_s:
            resultado.diagnostico.setdefault("advertencias", []).append("carril multimedia omitido por presupuesto")
            return
        inicio = time.perf_counter()
        try:
            fichas = self.buscador_media.buscar(ctx.variantes)
        except Exception as error:  # noqa: BLE001 -- el carril nunca tumba una consulta de documentos
            resultado.diagnostico.setdefault("advertencias", []).append(f"carril multimedia falló: {type(error).__name__}")
            return
        resultado.contrato_http["multimedia"] = fichas
        resultado.diagnostico["multimedia"] = {"publicadas": len(fichas),
                                                "ms": round((time.perf_counter() - inicio) * 1000, 1)}

    def _publicar(self, ctx, elegidos, eventos):
        perfil = self.perfil_instalacion
        with self._etapa("evidencia", ctx):
            # QA propone spans dentro de cada pasaje, sin ordenar fuentes ni
            # certificar que un porcentaje aislado responde toda la pregunta.
            ctx.diagnostico["contextos_resultados"] = eventos
            por_publicado = {c.chunk.chunk_id: c.chunk for c, _ in elegidos}
            if any(e["truncado"] for e in ctx.diagnostico["contextos_resultados"]):
                ctx.diagnostico["advertencias"].append("contexto de resultado truncado por presupuesto")
            publicados = {c.chunk.chunk_id for c, _ in elegidos}
            positivas = [l for l in ctx.lecturas if l.texto and l.s_qa > 0]
            preferida = max(positivas, key=lambda l: (l.s_qa, -l.indice_pasaje)) if positivas else None
            ctx.diagnostico["decision"] = {
                "seleccion_pasajes": "ranking", "qa_desplaza_pasajes": False,
                "pasaje_principal": elegidos[0][0].chunk.chunk_id if elegidos else None,
                "preferencia_qa": ctx.pasajes[preferida.indice_pasaje][0].chunk.chunk_id if preferida else None,
                "confianza_respuesta_calculada": False, "modo": "fuentes_ordenadas"}
            for lec in ctx.lecturas:
                candidato, texto = ctx.pasajes[lec.indice_pasaje]
                refs = ctx.contextos_lectura[lec.indice_pasaje].referencias_span(lec.inicio, lec.fin)
                # Un mapa más compacto puede llegar más lejos que el prefijo
                # fuente publicado. No destacar celdas omitidas por ese límite.
                publicado = por_publicado.get(candidato.chunk.chunk_id)
                refs = [r for r in refs if publicado is not None and
                        publicado.offset_inicio <= r["offset_inicio"] <= r["offset_fin"] <= publicado.offset_fin]
                if lec.texto and lec.s_qa > 0 and refs and candidato.chunk.chunk_id in publicados:
                    ctx.destacados[candidato.chunk.chunk_id] = [{
                        "tipo": "posible_fragmento", "referencias": refs}]
            ctx.evidencias = [EvidenceSpan(doc_id=c.chunk.doc_id, chunk_id=c.chunk.chunk_id, texto=texto,
                offset_inicio=c.chunk.offset_inicio, offset_fin=c.chunk.offset_inicio + len(texto),
                seccion_path=c.chunk.seccion_path, score=c.score) for c, texto in elegidos]
            validas, errores = self.verificador.verificar(ctx.evidencias, [c for c, _ in elegidos])
            if not validas:
                ctx.evidencias, ctx.destacados = [], {}
                ctx.diagnostico["advertencias"].extend(errores)
            ctx.diagnostico["evidencias"] = [e.model_dump(mode="json") for e in ctx.evidencias]
            ctx.diagnostico["regla"] = "recuperado" if ctx.evidencias else "sin_evidencia"
        with self._etapa("redaccion", ctx):
            bloques = []
            if not ctx.evidencias:
                estado = AssistantState.SIN_RESPUESTA
                from ipsis.recursos.mensajes import t

                mensaje = getattr(self.idioma, "interfaz", {}).get("search_empty") or t("app.search_empty")
                bloques = [{"tipo": "mensaje", "texto": mensaje}]
            else:
                estado = AssistantState.RELACIONADO
                from ipsis.recursos.mensajes import t

                intro = getattr(self.idioma, "interfaz", {}).get("ranked_sources")
                bloques.append({"tipo": "mensaje", "texto": intro.format(n=len(ctx.evidencias)) if intro
                                else t("app.ranked_sources", n=len(ctx.evidencias))})
                por_chunk = {c.chunk.chunk_id: c for c in ctx.candidatos}
                for evidencia in ctx.evidencias:
                    titulo = por_chunk[evidencia.chunk_id].chunk.doc_titulo
                    bloque = {"tipo": "pasaje", "texto": evidencia.texto,
                              "cita": titulo, "chunk_id": evidencia.chunk_id}
                    if evidencia.chunk_id in ctx.destacados:
                        bloque["destacados"] = ctx.destacados[evidencia.chunk_id]
                    bloques.append(bloque)
                mensaje = "\n\n".join((f"{i}. " if b.get("cita") else "") + b["texto"] +
                    (f" {b['cita']}." if b.get("cita") else "") for i, b in enumerate(bloques))
        por_chunk = {c.chunk.chunk_id: c.chunk for c, _ in elegidos}
        por_candidato = {c.chunk.chunk_id: c for c, _ in elegidos}
        fragmentos = [{"chunk_id": e.chunk_id, "doc_titulo": por_chunk[e.chunk_id].doc_titulo,
            "seccion": " > ".join(e.seccion_path), "version": por_chunk[e.chunk_id].version,
            "pagina": por_chunk[e.chunk_id].pagina, "offset_inicio": e.offset_inicio,
            "offset_fin": e.offset_fin, "texto": e.texto, "score": e.score, "doc_id": e.doc_id,
            "rango": por_chunk[e.chunk_id].metadata["rango_resultado"],
            "archivo_fuente": por_chunk[e.chunk_id].metadata["ventana_resultado"].get("archivo_fuente"),
            "alcance": por_chunk[e.chunk_id].metadata.get("alcance"),
            "rasgos": por_chunk[e.chunk_id].metadata.get("rasgos_distintivos"),
            "offset_coincidencia_inicio": por_chunk[e.chunk_id].metadata["ventana_resultado"]["coincidencia_inicio"],
            "offset_coincidencia_fin": por_chunk[e.chunk_id].metadata["ventana_resultado"]["coincidencia_fin"],
            "truncado": por_chunk[e.chunk_id].metadata["ventana_resultado"]["truncado"],
            "bloques_fuente": por_chunk[e.chunk_id].metadata.get("bloques_presentacion", []),
            "tipo_puntaje": "logit_reranker" if por_candidato[e.chunk_id].signals.reranker_score is not None
                            else "recuperacion"} for e in ctx.evidencias]
        for fragmento in fragmentos:
            extracto = inicio_extracto(por_chunk[fragmento["chunk_id"]])
            if extracto is not None:
                fragmento["offset_extracto_inicio"] = extracto
            if ctx.palabras:
                from ipsis.consulta.v2.coincidencias import coincidencias

                fragmento["halladas"], fragmento["ausentes"] = coincidencias(ctx.palabras, fragmento["texto"], " ".join(
                    filter(None, (fragmento["doc_titulo"], fragmento["seccion"], fragmento["alcance"]))), self.idioma)
            if por_chunk[fragmento["chunk_id"]].metadata.get("imagenes"):
                fragmento["imagenes"] = por_chunk[fragmento["chunk_id"]].metadata["imagenes"]
        diagnostico = QueryDiagnostic(backend=self.backend, pipeline=self.pipeline,
                                     perfil=perfil.perfil if perfil else None, **ctx.diagnostico).model_dump(mode="python")
        return construir_resultado(estado=estado, motivo=ctx.diagnostico["regla"], mensaje=mensaje,
            # Campos históricos: cero significa no calculado en este pipeline.
            confianza={"top1": 0.0, "margen": 0.0, "acuerdo_bm25": None},
            latencia_ms=int((time.perf_counter() - ctx.inicio) * 1000),
            plan="zona_gris" if ctx.evidencias else "sin_respuesta",
            diagnostico=diagnostico, evidencias=ctx.evidencias, fragmentos_http=fragmentos,
            bloques=bloques, modo_respuesta="fuentes_ordenadas")
