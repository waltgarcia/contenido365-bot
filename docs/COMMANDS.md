# Comandos del Bot

## Comandos Disponibles

### /start

Mensaje de bienvenida. Muestra una lista de todos los comandos disponibles y la informacion basica del bot.

### /menu

Abre un teclado inline con las 10 especialidades disponibles:
- Medicina Interna
- Cirugia General
- Pediatria
- Ginecologia y Obstetricia
- Dermatologia
- Oftalmologia
- Ortopedia
- Otorrinolaringologia
- Psiquiatria
- Urologia

Al seleccionar una especialidad, se muestran los numeros de los dias disponibles. Al seleccionar un dia, se muestra un resumen del contenido y las secciones como botones. Presionando una seccion se despliega su contenido completo.

### /dia [numero]

Acceso directo a un dia especifico. Si el dia existe en varias especialidades, se muestra un menu para elegir cual ver.

Ejemplos:
```
/dia 7
/dia 15
```

### /buscar [termino]

Busca el termino en los titulos y contenido de los 365 archivos. Muestra hasta 8 resultados con la especialidad, el dia y un fragmento del texto donde aparece la coincidencia.

Ejemplos:
```
/buscar hipertension
/buscar diabetes tipo 2
/buscar fractura cadera
```

### /diagnostico

Inicia el examen diagnostico. El bot pregunta si se desea el examen rapido (20 preguntas, aproximadamente 5 minutos) o completo (40 preguntas, aproximadamente 10 minutos).

Durante el examen:
- Cada pregunta tiene 4 opciones de respuesta.
- Despues de responder, se muestra si la respuesta fue correcta y la respuesta correcta en caso de error.
- Al finalizar, se muestra un resumen con:
  - Puntaje total.
  - Ranking de especialidades ordenado de menor a mayor rendimiento.
  - Sugerencia de navegacion por las areas debiles.

Los resultados se guardan en el perfil del usuario y pueden consultarse posteriormente con /perfil.

### /perfil

Muestra el perfil del usuario, incluyendo:
- Fecha del ultimo examen.
- Tipo de examen (rapido o completo).
- Puntaje obtenido.
- Barras de rendimiento por especialidad.

### /hoy

Muestra el numero del dia actual dentro del programa Contenido365 y sugiere comandos para acceder al contenido.

### /notificaciones

Activa o desactiva los recordatorios diarios. Es un comando de alternancia: si estan desactivadas, las activa y viceversa.

Cuando estan activadas, el usuario recibe mensajes automaticos a las 8:00, 10:00, 12:00, 14:00, 16:00, 18:00, 20:00 y 22:00 (huso horario del servidor) con el contenido programado para esa hora.

### /comentario

Permite al usuario escribir un mensaje que queda almacenado en la base de datos para revision del creador. Despues de escribir /comentario, el bot espera el texto del mensaje. Incluye el nombre de usuario y el texto.

Para cancelar el envio, usar /cancelar.

### /cancelar

Cancela la operacion actual. Util para salir del modo de captura de comentario.

## Navegacion Inline

Ademas de los comandos, el bot utiliza botones inline para la navegacion:

- **Menu de especialidades**: Botones con nombres de especialidades.
- **Selector de dias**: Botones numerados del 1 al N en filas de 5.
- **Secciones del dia**: Botones con titulos de cada seccion (##) del contenido.
- **Volver**: Boton "Volver a especialidades" / "Volver a especialidad" en cada nivel.
