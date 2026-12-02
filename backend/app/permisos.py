"""Permisos de los empleados: el dueño elige qué puede hacer cada uno. El dueño y el
superadmin pueden todo. Marca, equipo, cobros de Mercado Pago y asistente son solo del
dueño. El backend los controla en cada ruta (dependencias.requiere), no solo la interfaz."""

# (grupo, [(clave, qué habilita)])
CATALOGO: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Agenda y reservas",
        [
            ("agenda.ver", "Ver la agenda y el detalle de las reservas"),
            ("reservas.crear", "Cargar reservas y bloquear turnos"),
            ("reservas.modificar", "Mover reservas, marcar si vinieron y sumar adicionales"),
            ("reservas.cancelar", "Cancelar reservas y levantar bloqueos"),
            ("turnos_fijos", "Manejar turnos fijos y bloqueos fijos"),
        ],
    ),
    (
        "Caja y pagos",
        [
            ("caja.ver", "Ver la caja y sus movimientos"),
            ("pagos.registrar", "Registrar cobros en la cancha y señas en efectivo"),
        ],
    ),
    (
        "Precios",
        [
            ("precios.ver", "Ver horarios y precios"),
            ("precios.modificar", "Cambiar horarios y precios"),
        ],
    ),
    (
        "Canchas",
        [
            ("canchas.ver", "Ver las canchas"),
            ("canchas.modificar", "Agregar, cambiar o deshabilitar canchas"),
        ],
    ),
    ("Estadísticas", [("estadisticas", "Ver resultados, análisis e informes")]),
    ("Clientes", [("clientes.ver", "Ver los clientes y su historial de reservas")]),
    (
        "Configuración",
        [
            ("config.cancelacion", "Cambiar seña, cancelación y reglas de turnos fijos"),
            ("config.feriados", "Configurar feriados"),
            ("config.servicios", "Cambiar adicionales y cumpleaños"),
        ],
    ),
    (
        "Otros",
        [
            ("actividad.ver", "Ver el historial de actividad"),
            ("historias", "Armar historias de Instagram"),
        ],
    ),
]

TODOS: frozenset[str] = frozenset(clave for _, permisos in CATALOGO for clave, _ in permisos)
ETIQUETAS: dict[str, str] = {clave: texto for _, permisos in CATALOGO for clave, texto in permisos}

# Lo que podía hacer un empleado antes de los permisos (y lo que tiene uno nuevo si no se
# elige otra cosa): manejar la agenda y cobrar en la cancha.
POR_DEFECTO: list[str] = [
    "agenda.ver",
    "reservas.crear",
    "reservas.modificar",
    "reservas.cancelar",
    "turnos_fijos",
    "pagos.registrar",
    "historias",
]
