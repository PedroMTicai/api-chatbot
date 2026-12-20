import json

from pydantic import ValidationError

from app.schemas.chat import ChatSalida, HerramientaUsada
from app.schemas.prestamo import PrestamoEntrada
from app.services.modelo import predecir

NOMBRE_TOOL = "calcular_riesgo_impago"
MAX_VUELTAS = 4

SISTEMA = (
    "Eres un asistente de riesgo de un banco. Cuando tengas todos los datos de una solicitud de "
    "prestamo, llama a la herramienta calcular_riesgo_impago. Si falta algun dato, pidelo. "
    "Nunca inventes valores. Responde en espanol y de forma breve."
)


def leer_argumentos(texto):
    """YA HECHO: convierte el texto JSON de la tool en dict ({} si no es JSON valido)."""
    try:
        datos = json.loads(texto)
    except (json.JSONDecodeError, TypeError):
        return {}
    if isinstance(datos, dict):
        return datos
    return {}


def definir_tool():
    return {
        "type": "function",
        "function": {
            "name": NOMBRE_TOOL,
            "description": "Calcula la probabilidad de impago de una solicitud de préstamo y la decisión.",
            "parameters": PrestamoEntrada.model_json_schema(),
        },
    }


def ejecutar_tool(nombre, argumentos_json):
    if nombre != NOMBRE_TOOL:
        return {"ok": False, "error": f"Herramienta desconocida: {nombre}"}
    argumentos = leer_argumentos(argumentos_json)
    if not argumentos:
        return {"ok": False, "error": "Argumentos vacíos o JSON no válido"}
    try:
        entrada = PrestamoEntrada(**argumentos)
    except ValidationError as error:
        detalles = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        return {"ok": False, "error": "; ".join(detalles)}
    return {"ok": True, **predecir(entrada).model_dump()}


def responder(mensajes, llm):
    historial = [{"role": "system", "content": SISTEMA}] + [m.model_dump() for m in mensajes]
    herramientas = [definir_tool()]
    usada = None

    for _ in range(MAX_VUELTAS):
        respuesta = llm.completar(historial, herramientas)
        llamadas = respuesta.get("tool_calls") or []
        if not llamadas:
            return ChatSalida(respuesta=respuesta.get("content") or "", herramienta=usada)

        historial.append(respuesta)
        for llamada in llamadas:
            nombre = llamada["function"]["name"]
            argumentos = llamada["function"]["arguments"]
            resultado = ejecutar_tool(nombre, argumentos)
            historial.append({"role": "tool", "tool_call_id": llamada["id"],
                              "content": json.dumps(resultado, ensure_ascii=False)})
            usada = HerramientaUsada(nombre=nombre, argumentos=leer_argumentos(argumentos),
                                     resultado=resultado)

    return ChatSalida(respuesta="No he podido completar el cálculo. Revisa los datos.", herramienta=usada)
