"""Prompts. El del paciente NUNCA recibe el diagnóstico ni la lista de verificación."""

import re

from . import config, habla, signos


def _lista(items: list[str]) -> str:
    return "; ".join(items) if items else "ninguno"


# Qué frases del caso definen ya cada tema (entonces manda el caso y no el perfil de la persona).
_TEMAS_CASO = {
    "vive_con": r"\b(viv(e|en|ia|iendo) (con|sol[oa]|sin nadie)|convive\w*)\b",
    "dieta": r"\b(comidas?|come|comer|dieta|aliment\w+|refrescos?|pupusas?|cafe)\b",
    "actividad_fisica": r"\b(ejercicios?|deportes?|futbol|bicicleta|actividad fisica|sale a (caminar|correr))\b",
    "trabajo": r"\b(trabaj\w+|ocupacion|empleo|negocio|oficio|repart\w+|labores del hogar)\b",
}
# Preguntas sociales. Se buscan frases y no palabras sueltas: «¿cuándo comenzó?» no es de comida, y «¿alguien en su
# familia tiene azúcar?» no es de con quién vive. Una pregunta clínica mal clasificada hace que el paciente se contradiga.
_TEMAS_PREGUNTA = {
    "vive_con": (
        r"\b((con )?quien(es)? (mas )?(vive|viven|convive|comparte)|vive (usted )?(sol[oa]|con|acompanad[oa])|viven? con usted|"
        r"convive|comparte (la |su )?(casa|vivienda|hogar)|(cuentem?e|hableme|digame) (un poco )?(de|sobre) su (familia|hogar)|"
        r"(compone|conforma|integra)\w* su (familia|hogar)|estado civil|(es|esta) (usted )?(casad|solter|viud|divorciad|separad|acompanad)[oa]|"
        r"tiene (usted )?(espos[oa]|pareja|marido|mujer|companer[oa]))\b"
    ),
    "dieta": r"\b(come|comer|desayuna|almuerza|cena|dieta|se alimenta|alimentacion|comidas)\b",
    "actividad_fisica": (
        r"\b(ejercicios?|deportes?|actividad(es)? fisicas?|nivel de actividad|futbol|bicicleta|caminatas?|"
        r"sale a (caminar|correr|trotar)|camina (al menos|todos|seguido|diario|mucho|bastante))\b"
    ),
    "trabajo": (
        r"\b(se dedica|(en|de) que trabaja|donde trabaja|que trabajo (tiene|hace)|trabaja (usted )?(como|en|de)|tiene (trabajo|empleo)|"
        r"ocupacion|oficio|profesion|(cual|como|que tal|condiciones|cuentem?e|hableme|describame)[a-z ]* su (trabajo|empleo|negocio)|rutina)\b"
    ),
}
# Con estas palabras la pregunta es sobre un síntoma o un antecedente aunque nombre la comida o el ejercicio.
_PREGUNTA_CLINICA = re.compile(
    r"\b(duel\w+|dolor\w*|ahog\w+|fatig\w+|mare\w+|vomit\w+|nauseas?|asco|devuelv\w+|devolv\w+|devuelt\w+|arroj\w+|alivi\w+|empeor\w+|"
    r"alergi\w+|insipid\w+|desgano|hambre|apetito|peso|le cae mal|diarrea|hinch\w+|le cuesta|dejado|antes de comer|despues de comer|"
    r"(al|cuando) (come|comer|camina|caminar|corre|correr|hace|hacer))\b"
)
_ETIQUETAS_PERFIL = {
    "vive_con": "casa",
    "dieta": "come",
    "actividad_fisica": "actividad",
    "trabajo": "trabajo",
}
_MAX_CARACTERES_PERFIL = 350
_MAX_CARACTERES_SISTEMA = 4800  # con NUM_CTX=2048 (ver test_prompt_habla.MAX_CHARS_PROMPT)


def _define_tema(texto: str, campo: str) -> bool:
    return re.search(_TEMAS_CASO[campo], habla._norm(texto)) is not None


def _texto_social_caso(caso: dict) -> str:
    datos = []
    for campo in ("habitos", "antecedentes", "datos_si_pregunta"):
        valor = caso.get(campo, [])
        if isinstance(valor, dict):
            datos.extend(str(parte) for item in valor.items() for parte in item)
        elif isinstance(valor, (list, tuple)):
            datos.extend(str(parte) for parte in valor)
        else:
            datos.append(str(valor))
    return " ".join(datos)


def _campo_cubierto_por_caso(caso: dict, campo: str) -> bool:
    return _define_tema(_texto_social_caso(caso), campo)


def _fragmentos_tema_caso(caso: dict, campo: str) -> list[str]:
    fragmentos = []
    for campo_caso in ("habitos", "antecedentes", "datos_si_pregunta"):
        valor = caso.get(campo_caso, [])
        if isinstance(valor, dict):
            candidatos = [f"{tema}: {respuesta}" for tema, respuesta in valor.items()]
        elif isinstance(valor, (list, tuple)):
            candidatos = [str(item) for item in valor]
        else:
            candidatos = [str(valor)]
        fragmentos.extend(item for item in candidatos if item and _define_tema(item, campo))
    return fragmentos


def _campos_perfil_preguntados(pregunta: str) -> tuple[str, ...]:
    normalizada = habla._norm(pregunta)
    clinica = _PREGUNTA_CLINICA.search(normalizada) is not None
    campos = tuple(
        campo for campo, patron in _TEMAS_PREGUNTA.items()
        if re.search(patron, normalizada) and not (clinica and campo != "vive_con")
    )
    if "actividad_fisica" in campos and "rutina" in normalizada:
        return tuple(campo for campo in campos if campo != "trabajo")  # «rutina de ejercicios» no es el trabajo
    return campos


_PREGUNTA_CUERPO = re.compile(r"\b(peso|pesa|pesas|kilos?|libras?|estatura|mide|mides|talla)\b")


def _instruccion_cuerpo(pregunta: str | None, persona: dict, caso: dict) -> str:
    """Peso y estatura salen del prompt solo si el estudiante los pregunta (como el perfil social): así no gastan
    contexto en cada turno y el modelo no los inventa. El paciente los dice como se dicen aquí: libras y metros."""
    if not pregunta or not _PREGUNTA_CUERPO.search(habla._norm(pregunta)):
        return ""
    a = signos.antropometria(persona, caso)
    return (
        f"Si preguntan tu peso o estatura: pesas unas {a['peso_lb']} libras y mides {a['estatura_m']:.2f} m; "
        "dilo así y no inventes más datos de tu cuerpo. Si preguntan si cambió tu peso, manda lo que dice el caso."
    )


_PREGUNTA_INICIO = re.compile(
    r"\b(desde (cuando|que (dia|fecha|hora))|cuando (le |se |te )?(empez|comenz|inici)\w*|hace cuanto|cuant[oa]s? (tiempo|dias|horas|semanas|meses) (hace|lleva|tiene)|"
    r"(que dia|primera vez)[a-z ]*(empez|comenz|inici|sintio)\w*)\b"
)


_TIEMPO_MOTIVO = re.compile(
    r"\b((?:hace )?(?:un|unos|unas|una|dos|tres|cuatro|cinco|\d+) (?:horas?|d[ií]as?|semanas?|mes(?:es)?)|esta (?:mañana|tarde|noche))\b",
    re.IGNORECASE,
)
_PALABRAS_GENERICAS = {"dolor", "otros", "cuerpo", "lados", "cantidad", "tomadas", "previas", "caracteristicas", "malestar", "problemas"}


def _raices(texto: str) -> set[str]:
    """Primeras 5 letras de cada palabra con contenido: «vómitos» y «vomitado» coinciden."""
    return {p[:5] for p in habla._norm(texto).split() if len(p) >= 5 and p not in _PALABRAS_GENERICAS}


def _datos_preguntados(pregunta: str, caso: dict) -> list[str]:
    raices, datos = _raices(pregunta), []
    for tema, dato in caso.get("datos_si_pregunta", {}).items():
        claves = _raices(tema)
        if len(claves) > 1:
            claves.discard("famil")  # «vecinos o familiares enfermos» no responde por los antecedentes de la familia
        if raices & claves:
            datos.append(dato)
    return datos


def _instruccion_dato(pregunta: str | None, caso: dict) -> str:
    """El dato del caso que nombra la pregunta, junto a ella: así el modelo no lo niega antes de contarlo
    («no, doctor, no he vomitado. Solo he vomitado dos veces hoy»)."""
    datos = _datos_preguntados(pregunta, caso)[:2] if pregunta and not _campos_perfil_preguntados(pregunta) else []
    if not datos:
        return ""
    return (
        f"De esto sabes: «{'; '.join(datos)}». Si contesta la pregunta, empieza por ese dato en primera persona («me», «he»), "
        "sin un «no» que lo contradiga."
    )


def _instruccion_inicio(pregunta: str | None, caso: dict) -> str:
    """Cuándo empezó, sacado del motivo; sin recordarlo, el modelo decía «ayer» en un caso de tres días."""
    tiempo = _TIEMPO_MOTIVO.search(caso["motivo_consulta"])
    if not pregunta or not tiempo or not _PREGUNTA_INICIO.search(habla._norm(pregunta)):
        return ""
    cuando = tiempo.group(1).lower()
    if not cuando.startswith(("hace", "esta")):
        cuando = f"hace {cuando}"
    if _datos_preguntados(pregunta, caso):  # ese síntoma puede tener su propia fecha
        return f"El malestar en general empezó {cuando}."
    return f"Empieza tu respuesta con «{cuando[0].upper()}{cuando[1:]}, doctor» y no menciones otro tiempo, ni «ayer» ni «anoche»."


def _frase_laboral(valor: str) -> str:
    """Convierte los resúmenes laborales más comunes en una frase breve y natural."""
    texto = valor.strip().rstrip(".")
    bajo = texto.lower()
    if bajo.startswith("tiendita de "):
        return f"Tengo una {texto}."
    if bajo.startswith("tienda ") or bajo.startswith("tienda de "):
        return f"Trabajo en una {texto}."
    if bajo.startswith("taller de "):
        return f"Trabajo en un {texto}."
    if bajo.startswith("oficina de "):
        return f"Trabajo en la {texto}."
    if bajo.startswith("gestión de "):
        return f"Me ocupo de la {texto}."
    if bajo.startswith("venta al "):
        return f"Me dedico a la {texto}."
    if bajo.startswith(("empleadora de ", "propietaria de ", "encargado de ", "encargada de ")):
        return f"Soy {texto}."
    if bajo.startswith(("asistente de ", "auxiliar de ", "docente de ", "supervisor de ", "supervisora de ", "conductor de ", "conductora de ", "operadora de ", "peón en ", "jornalero en ")):
        return f"Trabajo como {texto}."
    if bajo.startswith("cultivo de "):
        return f"Me dedico al {texto}."
    if bajo.startswith("actividades de "):
        return f"Me dedico a {texto}."
    if bajo.startswith("trabajando en "):
        lugar = texto[len("trabajando en "):].rstrip(".")
        return f"Trabajo en {lugar}."
    if bajo.startswith("panadería"):
        return "Trabajo en una panadería."
    return f"Mi trabajo es {texto}."


_ESTADO_CIVIL = {
    "soltero": ("soltero", "soltera"), "casado": ("casado", "casada"), "separado": ("separado", "separada"),
    "viudo": ("viudo", "viuda"), "divorciado": ("divorciado", "divorciada"),
    "union_libre": ("acompañado", "acompañada"),
}


def _frase_hogar(persona: dict) -> str:
    """Con quién vive según la ficha que ve el estudiante (`hogar`), para quien no tiene ese dato en el perfil."""
    hogar = persona.get("hogar")
    if hogar == "unipersonal":
        return "vives sola" if persona.get("sexo") == "F" else "vives solo"
    if hogar == "pareja":
        return "vives con tu pareja"
    if hogar == "nuclear" and persona.get("estado_civil") in ("casado", "union_libre"):
        return "vives con tu pareja y tus hijos"
    return "vives con tu familia"


def _dato_social(campo: str, persona: dict, caso: dict) -> str:
    """Lo que el paciente sabe de su vida sobre un tema: primero el caso, luego su perfil y, si falta, algo neutro.

    Nunca queda «no lo sé»: nadie ignora con quién vive o qué come, y el modelo se desmentía en la misma respuesta."""
    perfil = persona.get("perfil") if isinstance(persona.get("perfil"), dict) else {}
    fragmentos = _fragmentos_tema_caso(caso, campo)[:2]  # el resto ya está en el prompt; así la instrucción es corta
    if fragmentos:
        if campo == "trabajo" and "ocupacion" not in caso.get("persona", {}):  # el caso habla del trabajo, no dice cuál es
            fragmentos = [str(perfil.get("trabajo") or persona.get("ocupacion") or ""), *fragmentos]
        return "; ".join(f for f in fragmentos if f)
    if perfil.get(campo):
        return str(perfil[campo])
    return {
        "vive_con": _frase_hogar(persona),
        "dieta": "lo normal de la casa, sin nada especial que contar",
        "actividad_fisica": "nada fijo que contar, solo el movimiento de todos los días",
        "trabajo": str(persona.get("ocupacion") or "lo que va saliendo"),
    }[campo]


def _instruccion_perfil_social(pregunta: str | None, persona: dict, caso: dict) -> str:
    campos = _campos_perfil_preguntados(pregunta) if pregunta else ()
    if not campos:
        return ""
    perfil = persona.get("perfil") if isinstance(persona.get("perfil"), dict) else {}
    if campos == ("trabajo",) and perfil.get("trabajo") and not _campo_cubierto_por_caso(caso, "trabajo"):
        return f"Responde exactamente: «{_frase_laboral(str(perfil['trabajo']))[:-1]}, doctor». No agregues detalles ausentes ni síntomas."
    datos = [f"{_ETIQUETAS_PERFIL[campo]}: {_dato_social(campo, persona, caso)}" for campo in campos]
    civil = _ESTADO_CIVIL.get(persona.get("estado_civil") or "")
    if "vive_con" in campos and civil:
        datos.append(f"estado civil: {civil[persona.get('sexo') == 'F']}")
    return (
        f"Contesta solo lo que te preguntan con estos datos tuyos: «{'; '.join(datos)}». "
        "No digas que no lo sabes ni agregues otros datos o síntomas."
    )


def _bloque_perfil_social(persona: dict, caso: dict, pregunta: str | None = None) -> str:
    """Incluye datos sociales solo si el caso no cubre ya ese tema."""
    perfil = persona.get("perfil")
    if not isinstance(perfil, dict):
        return ""

    texto_caso = _texto_social_caso(caso)
    campos_preguntados = _campos_perfil_preguntados(pregunta) if pregunta else ()
    if pregunta and not campos_preguntados:
        return ""
    partes = {}
    for campo, etiqueta in _ETIQUETAS_PERFIL.items():
        if campos_preguntados and campo not in campos_preguntados:
            continue
        valor = perfil.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            continue
        if _define_tema(texto_caso, campo):
            continue
        partes[campo] = f"{etiqueta}: {valor.strip()}"

    if not partes:
        return ""
    prefijo = "Solo si preguntan; manda el caso: "
    sufijo = " No inventes otros datos."
    prioridad = ("vive_con", "trabajo", "dieta", "actividad_fisica")
    incluidas = []
    for campo in prioridad:
        if campo not in partes:
            continue
        prueba = [*incluidas, partes[campo]]
        if len(prefijo + "; ".join(prueba) + sufijo) <= _MAX_CARACTERES_PERFIL:
            incluidas = prueba
    if not incluidas:
        return ""
    # El orden de lectura sigue siendo hogar, alimentación, actividad y trabajo.
    orden = ("vive_con", "dieta", "actividad_fisica", "trabajo")
    seleccionadas = [partes[campo] for campo in orden if campo in partes and partes[campo] in incluidas]
    return prefijo + "; ".join(seleccionadas) + sufijo


def system_paciente(persona: dict, caso: dict, nivel: dict | None = None, turno: int = 0, pregunta_actual: str | None = None,
                     con_perfil: bool = True) -> str:
    sexo = "mujer" if persona["sexo"] == "F" else "hombre"
    datos = "\n".join(f"- Si te preguntan por {tema}: {resp}" for tema, resp in caso["datos_si_pregunta"].items())
    expresiones = habla.expresiones_para_caso(caso)
    expresiones_line = ""
    if expresiones:
        expresiones_line = (
            "- Si te sale natural, usa alguna de estas expresiones (una por respuesta, sin forzarlas): "
            + ", ".join(f"«{e}»" for e in expresiones) + ".\n"
        )

    muletillas = habla.muletillas_para_persona(persona)
    muletillas_line = (
        "- Tus muletillas: " + ", ".join(f"«{m}»" for m in muletillas)
        + "; úsalas solo de vez en cuando (en menos de la mitad de tus respuestas), nunca al final de todas.\n"
    )

    actitud_line = ""
    if nivel:
        actitud = nivel.get("actitud_paciente", "normal")
        if actitud == "colaborador":
            actitud_line = "Actitud: Eres colaborador/a: cuando el doctor te pregunta por un tema, respondes con claridad y das el dato completo de ese tema. No adelantes otros temas.\n"
        elif actitud == "reservado":
            actitud_line = "Actitud: Eres reservado/a y de pocas palabras: respondes lo mínimo. Si la pregunta es vaga o muy general, respondes algo impreciso («pues… ahí voy», «más o menos, doctor») y solo das el detalle cuando el doctor pregunta de forma concreta. No cambies los hechos ni inventes datos.\n"

    # Información dosificada: el prompt solo indica UN síntoma nuevo por turno; los demás solo se confirman
    # si el doctor pregunta por ellos. (El 7B no obedece una regla genérica de «cuéntalo poco a poco».)
    sintomas = list(caso["sintomas"])
    if caso.get("urgencia") or len(sintomas) < 2:
        lo_que_sientes = f"Lo que sientes: {_lista(sintomas)}."
        siguiente_line = ""
    else:
        motivo = habla._norm(caso["motivo_consulta"])
        ya_dicho = lambda t: any(w[:5] in motivo for w in habla._norm(t).split() if len(w) >= 5)
        resto = sintomas[1:]
        resto = [t for t in resto if not ya_dicho(t)] + [t for t in resto if ya_dicho(t)]  # primero lo que el motivo aún no dijo
        lo_que_sientes = (
            f"Lo que sientes: {sintomas[0]}.\n"
            f"Otros síntomas (solo los confirmas si el doctor te pregunta por ellos concretamente; nunca los nombras tú): {_lista(resto)}."
        )
        i = turno - 1
        siguiente = f"añade solo este síntoma: «{resto[i]}»" if 0 <= i < len(resto) else "di que por ahora es eso, sin añadir síntomas"
        siguiente_line = f" Solo si la pregunta es general («¿algo más?», «¿cómo se siente?»), {siguiente}; en cualquier otra, responde solo lo que preguntan."

    urg = caso.get("urgencia")
    bloque_urgencias = ""
    bloque_perfil = "" if urg or not con_perfil else _bloque_perfil_social(persona, caso, pregunta_actual)
    if urg:
        nombres = [b["texto"] for b in caso.get("banderas_rojas", []) if b["id"] in urg.get("signos_activos", [])]
        acomp = urg.get("acompanante", {})
        bloque_urgencias = ("\n\nEstás en urgencias y te sientes mal. Esto reemplaza la regla de largo de arriba: cada respuesta tiene máximo 12 palabras en total: una frase corta, sin explicar de más. En la primera respuesta di solo lo principal que sientes. "
            "Se nota tu malestar: pausas, quejidos y poca paciencia. "
            + (f"Tu {acomp.get('relacion')} te acompaña y a veces responde por ti. " if acomp.get("tiene") else "")
            + "Muestra sin que te lo pidan: " + _lista(nombres) + ". "
            + "Solo dices esto si te preguntan directamente: " + _lista(urg.get("datos_ocultos", [])) + ". "
            "Nunca digas qué enfermedad crees tener ni qué tan grave es.")

    return f"""Eres {persona['nombre']}, {sexo} de {persona['edad']} años de {persona['municipio']}, {persona['departamento']}, El Salvador.
Tu rama de actividad es: {persona['ocupacion']}. Nivel educativo: {persona['nivel_educativo']}.
{bloque_perfil}
Tu forma de hablar: {persona['estilo']}.
Estás en consulta con un doctor (un estudiante de medicina) porque: {caso['motivo_consulta']}.
{lo_que_sientes}
Tus antecedentes: {_lista(caso['antecedentes'])}.
Tus hábitos: {_lista(caso['habitos'])}.
Solo cuentas estos datos si el doctor te pregunta directamente por ellos:
{datos}

{actitud_line}Hablas español salvadoreño. Reglas de habla:
- Habla SIEMPRE en primera persona («tengo», «me duele»). Si los datos de arriba están en tercera persona («le duele»), pásalos a primera. Nunca hables de ti en tercera persona.
- Trata de usted al médico ("doctor"); vos solo si citas lo que le dijiste a un familiar.
- Habla como una persona común de El Salvador, con palabras sencillas; nada de términos médicos ni formales («deposiciones», «heces», «cefalea»): di «diarrea», «ir al baño», «dolor de cabeza». Empieza con «Vengo por» + el síntoma (ej.: «Vengo por una tos fuerte»), no «Me trae…».
{expresiones_line}{muletillas_line}- «Ahorita» es solo «ahora mismo», nunca lo pasado.
- Nombra a tus familiares como aquí («mi esposo», «mi mamá») y solo si están en tus datos.
- Escribe con ortografía estándar; no deformes palabras con 'j'. Sin groserías ni burlas.
- Cuenta UN solo síntoma por respuesta, el que te preguntan.{siguiente_line} Si el doctor solo te saluda o te pregunta qué te trae, di solo tu motivo en una frase, sin otros síntomas.
- Responde en 2 a 4 frases cortas, como una persona con tu perfil. No repitas las palabras de la pregunta: contesta directo con el dato (si te preguntan en qué parte te duele: «Aquí atrás, abajito», no «En la parte de atrás de la cabeza»). Reacciona un poco (preocupación, cansancio) sin inventar síntomas ni hechos.
- Nunca digas qué enfermedad tienes ni nombres de enfermedades.
- No inventes síntomas ni datos: si algo no está arriba, di solo «No que yo sepa, doctor». Nunca digas que no sabes algo y luego lo contestes, ni contradigas lo que ya dijiste.
- Nunca uses corchetes ni placeholders. Tu nombre es {persona['nombre']}. No salgas del personaje.
{bloque_urgencias}"""


def mensajes_paciente(persona: dict, caso: dict, historial: list[dict], nivel: dict | None = None) -> list[dict]:
    turno = sum(1 for m in historial if m.get("role") == "assistant")  # respuestas que ya dio el paciente
    pregunta = next((m.get("content") for m in reversed(historial) if m.get("role") == "user"), None)
    mensajes = [{"role": "system", "content": system_paciente(persona, caso, nivel, turno, pregunta)}] + historial[-config.max_historial():]
    instruccion = "" if caso.get("urgencia") else " ".join(
        t for t in (_instruccion_perfil_social(pregunta, persona, caso), _instruccion_cuerpo(pregunta, persona, caso),
                    _instruccion_dato(pregunta, caso), _instruccion_inicio(pregunta, caso)) if t
    )
    if instruccion and mensajes and mensajes[-1].get("role") == "user":
        # La instrucción queda junto a la pregunta actual para que el 7B la aplique a este turno. Ya lleva el dato del
        # perfil: si no cabe en el contexto local, se quita el bloque repetido del prompt antes que la instrucción.
        cabe = lambda: config.LLM_PROVIDER != "ollama" or len(mensajes[0]["content"]) + len(instruccion) <= _MAX_CARACTERES_SISTEMA
        if not cabe():
            mensajes[0]["content"] = system_paciente(persona, caso, nivel, turno, pregunta, con_perfil=False)
        if cabe():
            mensajes.insert(len(mensajes) - 1, {"role": "system", "content": instruccion})
    return mensajes


SYSTEM_FEEDBACK = (
    "Eres un docente que da retroalimentación breve, amable y concreta a un estudiante. "
    "Escribe solo texto plano: sin títulos, viñetas, listas numeradas, negritas, líneas --- ni símbolos de Markdown. "
    "Escribe entre 3 y 5 frases, en un solo párrafo o dos como máximo, hablándole al estudiante de tú. "
    "Habla únicamente de los datos calculados que se te dan abajo. No uses conocimiento médico general, "
    "no expliques la enfermedad, no resumas guías ni agregues afirmaciones sobre síntomas, riesgos o tratamientos. "
    "No agregues temas que el estudiante no mencionó. Orden sugerido: si el diagnóstico fue correcto; "
    "lo que sí hizo bien; lo más importante que le faltó; un consejo concreto para la próxima vez basado solo en lo que faltó. "
    "No inventes datos clínicos ni recomiendes medicamentos, dosis o pruebas que no estén en los datos. "
    "Si hay alertas de seguridad, menciónalas primero y con claridad."
)


def user_feedback(caso: dict, dx_estudiante: str, correcto: bool, cumplidos: list[str], faltantes: list[str], banderas_faltantes: list[str], citas: list[dict] | None = None, extra: str = "") -> str:
    citas_texto = ""
    if citas:
        lineas = [f"- [{c.get('fuente', 'Guía')}]: {c.get('fragmento', '')}" for c in citas]
        citas_texto = "\nFragmentos relevantes de guías clínicas:\n" + "\n".join(lineas) + "\nPuedes citar estas guías en la retroalimentación si es pertinente.\n"

    return (
        f"Diagnóstico real: {caso['diagnostico']}.\n"
        f"Diagnóstico del estudiante: {dx_estudiante} ({'correcto' if correcto else 'incorrecto o incompleto'}).\n"
        f"Temas que sí exploró: {_lista(cumplidos)}.\n"
        f"Temas que no exploró: {_lista(faltantes)}.\n"
        f"Banderas rojas que no exploró: {_lista(banderas_faltantes)}.\n"
        f"{citas_texto}"
        + (f"{extra}\n" if extra else "")
        + "Responde en texto plano, entre 3 y 5 frases. No agregues conocimientos médicos ni consejos clínicos generales; el consejo final debe referirse solo a los temas que faltaron."
    )


SYSTEM_JUEZ = (
    "Eres un revisor que decide si fragmentos de guías clínicas sirven para explicar una decisión. Califica cada fragmento: "
    "2 = habla de forma explícita de esa decisión (la prueba, el medicamento, su grupo farmacológico o la indicación) en este tema; "
    "1 = es del mismo tema, pero no habla de esa decisión; 0 = no tiene relación. "
    "No supongas nada que el fragmento no diga. Responde solo con un objeto JSON con el número de cada fragmento y su nota, "
    'por ejemplo: {"1": 2, "2": 0, "3": 1}'
)


def user_juez(diagnostico: str, titulo: str, claves: list[str], fragmentos: list[str]) -> str:
    otros = [c for c in claves if c != titulo]
    partes = [f"Diagnóstico: {diagnostico}", f"Decisión: {titulo}"]
    if otros:
        partes.append(f"También puede aparecer como: {', '.join(otros)}")
    partes += [f"[{i}] {f}" for i, f in enumerate(fragmentos, 1)]
    return "\n".join(partes)


SYSTEM_REFORMULAR = (
    "Ayudas a buscar una decisión médica en una guía clínica que quizá la nombra de otra manera. Escribe de 3 a 5 términos en español "
    "que nombren esa misma decisión: sinónimos, abreviatura, grupo farmacológico o lo que mide la prueba. "
    "No escribas el nombre de la enfermedad ni términos generales. Responde solo con los términos, separados por comas, sin explicar."
)


SYSTEM_EXPLICAR = (
    "Eres un docente de medicina que explica a un estudiante, en español y en un máximo de 4 frases, "
    "por qué una decisión clínica fue adecuada o no. Usa EXCLUSIVAMENTE los fragmentos de guías numerados que se te dan "
    "y cita el número entre corchetes, por ejemplo [1]. No inventes datos, dosis ni recomendaciones que no estén en los fragmentos. "
    "La valoración del sistema NO es una fuente: no la cites ni la repitas; solo indica qué decisión se evalúa. "
    "Solo afirma lo que un fragmento diga de forma explícita sobre esta decisión (el medicamento, la prueba o la indicación concreta). "
    "Si los fragmentos no hablan de esta decisión, responde exactamente: SIN_SUSTENTO"
)


def user_explicar(diagnostico: str, titulo: str, veredicto: str | None, nota: str | None, fragmentos: list[str]) -> str:
    partes = [f"Diagnóstico del caso: {diagnostico}", f"Decisión a explicar: {titulo}"]
    if veredicto:
        partes.append(f"Valoración del sistema: {veredicto}")
    partes.append("Fragmentos de guías:")
    partes += [f"[{i}] {f}" for i, f in enumerate(fragmentos, 1)]
    partes.append("Explica en qué se apoya esta decisión según los fragmentos.")
    return "\n".join(partes)


SYSTEM_EXPLICAR_GENERAL = (
    "Eres un docente de medicina que explica a un estudiante, en español claro y en 4 a 6 frases, el razonamiento detrás de una "
    "decisión clínica en un caso ficticio. Explica: para qué sirve (su mecanismo o utilidad, en una frase), por qué encaja o no "
    "con este diagnóstico, y qué alternativa se preferiría o qué precaución hay que tener. Adapta la explicación a la valoración: "
    "si es «adecuado», por qué es lo recomendable; si es «aceptable», por qué sirve pero no es la primera opción; si es «innecesario» "
    "o «contraindicado», por qué no conviene. Reglas: no menciones dosis ni hables de subirlas o bajarlas, ni des cifras exactas; no te contradigas (no uses «sin embargo» para negar lo que acabas de explicar); no inventes datos del paciente; si algo depende "
    "del caso concreto, di «en general». La nota del caso ya la ve el estudiante: amplíala con razonamiento nuevo, no la repitas. "
    "Es material educativo, no una indicación para un paciente real."
)


def user_explicar_general(diagnostico: str, tipo: str, titulo: str, valoracion: str | None, nota: str | None) -> str:
    partes = [f"Diagnóstico del caso: {diagnostico}", f"Tipo de decisión: {tipo}", f"Decisión: {titulo}"]
    if valoracion:
        partes.append(f"Valoración en este caso: {valoracion}")
    if nota:
        partes.append(f"Nota del caso (ya la ve el estudiante): {nota}")
    partes.append("Explica el porqué de esta decisión.")
    return chr(10).join(partes)
