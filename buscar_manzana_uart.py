# Librerias necesarias para el funcionamiento del programa
import time
import serial
import cv2
import json
import os

# Librerias para controlar la camara y utilizar el modelo de inteligencia artificial
from picamera2 import Picamera2
from ultralytics import YOLO


# ---------------- CONFIGURACION ----------------

# Puerto UART utilizado para comunicarse con el ESP32-C6
# y velocidad de transmision de 115200 baudios.
PUERTO = "/dev/ttyAMA0"
BAUDIOS = 115200

# Tiempo maximo que dura cada busqueda de la manzana.
TIEMPO_BUSQUEDA = 6

# Numero de detecciones consecutivas necesarias para
# confirmar que realmente se encontro una manzana.
DETECCIONES_NECESARIAS = 3

# Confianza minima que debe tener la deteccion del modelo YOLO.
CONFIANZA = 0.40

# Archivo donde se guarda el estado del sistema de vision.
# Este archivo es utilizado por el monitor web.
ARCHIVO_ESTADO = "/tmp/robot_vision_estado.json"


# ---------------- ESTADO DEL MONITOR ----------------

# Variables que contienen la informacion que se muestra
# en el monitor web, como el estado del programa,
# los FPS, los mensajes recibidos y las respuestas enviadas.
estado_monitor = {
    "estado": "INICIANDO",
    "fps": 0,
    "ultimo_mensaje_esp32": "",
    "ultima_respuesta": "",
    "actualizado": 0,
    "error": ""
}


# Funcion encargada de guardar el estado actual del sistema
# en un archivo JSON para que pueda ser consultado externamente.
def guardar_estado():

    # Se registra el momento de la ultima actualizacion.
    estado_monitor["actualizado"] = time.time()

    # Se utiliza un archivo temporal para evitar que el monitor
    # lea el archivo mientras se esta escribiendo.
    temporal = ARCHIVO_ESTADO + ".tmp"

    try:
        with open(temporal, "w") as archivo:
            json.dump(estado_monitor, archivo)

        # Se reemplaza el archivo anterior por el nuevo.
        # Esta operacion evita dejar un archivo incompleto.
        os.replace(temporal, ARCHIVO_ESTADO)

    except OSError as error:
        print(f"Error guardando estado del monitor: {error}", flush=True)


# ---------------- INICIALIZACION ----------------

# Se carga el modelo de inteligencia artificial YOLOv8n.
# Este modelo es el encargado de reconocer los objetos
# presentes en las imagenes capturadas por la camara.
print("Cargando modelo YOLO...", flush=True)

estado_monitor["estado"] = "CARGANDO_MODELO"
guardar_estado()

modelo = YOLO("yolov8n.pt")

# Se inicializa la comunicacion serial UART con el ESP32-C6.
# El tiempo de espera permite que el programa no se quede
# bloqueado indefinidamente esperando un mensaje.
uart = serial.Serial(
    PUERTO,
    BAUDIOS,
    timeout=0.2
)

# Se inicializa la camara Raspberry Pi Camera Module 3 Wide.
camara = Picamera2()

# Se configura la camara para obtener imagenes de 640x480
# en formato RGB888, utilizadas posteriormente por YOLO.
config = camara.create_preview_configuration(
    main={
        "size": (640, 480),
        "format": "RGB888"
    }
)

camara.configure(config)

# Una vez inicializados los componentes, el programa queda
# esperando una orden de busqueda enviada por el ESP32-C6.
estado_monitor["estado"] = "ESPERANDO_ORDEN"
guardar_estado()

print("Sistema listo. Esperando BUSCAR_MANZANA...", flush=True)


# ---------------- BUSQUEDA DE MANZANA ----------------

# Esta funcion realiza el proceso de captura y reconocimiento
# visual. Solamente se ejecuta cuando el ESP32-C6 solicita
# una busqueda mediante el mensaje BUSCAR_MANZANA.
def buscar_manzana():

    # Contador de detecciones consecutivas.
    # Si en un fotograma no se reconoce una manzana,
    # el contador vuelve a cero.
    detecciones_seguidas = 0

    # Variable que indica si se confirmo el reconocimiento.
    encontrada = False

    # Se registra el inicio para limitar la busqueda a 6 segundos.
    inicio = time.monotonic()

    # Variables utilizadas para calcular los fotogramas por segundo.
    fotogramas = 0
    tiempo_fps = time.monotonic()
    fps_actual = 0

    # Se actualiza el estado del monitor para indicar que
    # el sistema se encuentra realizando una busqueda visual.
    estado_monitor["estado"] = "BUSCANDO_MANZANA"
    estado_monitor["fps"] = 0
    estado_monitor["error"] = ""
    guardar_estado()

    print("Activando camara...", flush=True)

    # Se inicia la captura de imagenes.
    camara.start()

    try:

        # El ciclo se mantiene activo mientras no se supere
        # el tiempo maximo establecido para la busqueda.
        while time.monotonic() - inicio < TIEMPO_BUSQUEDA:

            # Se obtiene un fotograma de la camara.
            frame = camara.capture_array()

            # Se gira la imagen 180 grados para corregir
            # la orientacion fisica con la que esta montada.
            frame = cv2.rotate(frame, cv2.ROTATE_180)

            # Se procesa la imagen mediante YOLOv8n.
            resultado = modelo.predict(
                source=frame,
                imgsz=416,
                conf=CONFIANZA,

                # La clase 47 corresponde a la manzana
                # dentro de las clases del modelo COCO.
                # De esta manera se ignoran otros objetos.
                classes=[47],

                verbose=False
            )[0]

            # Se incrementa el contador de fotogramas procesados.
            fotogramas += 1

            # Se calcula la cantidad de fotogramas por segundo.
            # La actualizacion se realiza aproximadamente cada segundo.
            ahora = time.monotonic()
            intervalo = ahora - tiempo_fps

            if intervalo >= 1.0:
                fps_actual = round(fotogramas / intervalo, 1)
                fotogramas = 0
                tiempo_fps = ahora

            # Se comprueba si YOLO encontro al menos una manzana
            # en el fotograma procesado.
            hay_manzana = len(resultado.boxes) > 0

            if hay_manzana:

                # Si se detecta una manzana, aumenta el contador
                # de detecciones consecutivas.
                detecciones_seguidas += 1

            else:

                # Si no se detecta una manzana, se reinicia
                # el contador para evitar confirmar detecciones
                # que no se presentan de manera consecutiva.
                detecciones_seguidas = 0

            # La manzana se considera encontrada cuando aparece
            # en al menos tres fotogramas consecutivos.
            if detecciones_seguidas >= DETECCIONES_NECESARIAS:
                encontrada = True

            # Se actualiza la informacion que se muestra
            # en el monitor web durante la busqueda.
            estado_monitor["fps"] = fps_actual
            guardar_estado()

            # Esta seccion permite mostrar las detecciones en pantalla
            # durante la depuracion del programa.
            # Se encuentra desactivada para trabajar sin monitor
            # conectado a la Raspberry Pi.
            #
            # imagen = resultado.plot()
            # cv2.imshow("Vision - Cuadrupedo", imagen)
            # if cv2.waitKey(1) & 0xFF == ord("q"):
            #     break

            # Si se confirmo la deteccion de la manzana,
            # termina anticipadamente el proceso de busqueda.
            if encontrada:
                break

    finally:

        # Al terminar la busqueda se detiene la camara
        # y se cierran las ventanas de OpenCV, si existen.
        camara.stop()
        cv2.destroyAllWindows()

    # Se devuelve el resultado de la busqueda.
    # Este valor sera enviado posteriormente al ESP32-C6.
    if encontrada:
        return "ENCONTRADA"

    return "NO_ENCONTRADA"


# ---------------- COMUNICACION UART ----------------

# Variable utilizada para controlar cada cuanto se actualiza
# el archivo JSON mientras el programa espera una solicitud.
ultimo_guardado = time.monotonic()

try:

    # Ciclo principal del programa.
    # Se mantiene activo esperando mensajes provenientes
    # del ESP32-C6 mediante comunicacion UART.
    while True:

        # Se lee una linea recibida por el puerto serial.
        linea = uart.readline()

        if not linea:

            # Si no se recibe ningun mensaje, se mantiene
            # actualizado el monitor aproximadamente cada segundo.
            ahora = time.monotonic()

            if ahora - ultimo_guardado >= 1.0:
                guardar_estado()
                ultimo_guardado = ahora

            continue

        # Se convierte la informacion recibida a texto UTF-8
        # y se eliminan los saltos de linea y espacios sobrantes.
        mensaje = linea.decode(
            "utf-8",
            errors="replace"
        ).strip()

        # Se ignoran los mensajes vacios.
        if not mensaje:
            continue

        print(f"ESP32-C6 -> Raspberry: {mensaje}", flush=True)

        # Se guarda el ultimo mensaje recibido para mostrarlo
        # posteriormente en el monitor web.
        estado_monitor["ultimo_mensaje_esp32"] = mensaje
        estado_monitor["error"] = ""
        guardar_estado()

        # Si el mensaje recibido solicita buscar una manzana,
        # se ejecuta la funcion de vision artificial.
        if mensaje == "BUSCAR_MANZANA":

            try:

                respuesta = buscar_manzana()

            except Exception as error:

                # Si ocurre algun problema durante el procesamiento
                # de imagenes, se genera una respuesta de error.
                print(f"Error de vision: {error}", flush=True)

                respuesta = "ERROR_VISION"

                estado_monitor["estado"] = "ERROR_VISION"
                estado_monitor["error"] = str(error)
                guardar_estado()

            # Se envia el resultado al ESP32-C6 mediante UART.
            # El salto de linea permite identificar el final del mensaje.
            uart.write((respuesta + "\n").encode("utf-8"))
            uart.flush()

            # Se actualiza el estado del monitor con la respuesta enviada.
            estado_monitor["ultima_respuesta"] = respuesta

            if respuesta == "ERROR_VISION":
                estado_monitor["estado"] = "ERROR_VISION"
            else:
                estado_monitor["estado"] = respuesta

            guardar_estado()

            print(f"Raspberry -> ESP32-C6: {respuesta}", flush=True)

        # Este mensaje se utiliza para indicar que el ESP32-C6
        # recibio correctamente una respuesta anterior.
        elif mensaje == "RECIBIDO":
            print("La ESP32-C6 confirmo la recepcion.", flush=True)

except KeyboardInterrupt:

    # Permite cerrar el programa de forma controlada
    # cuando se interrumpe manualmente desde la terminal.
    print("\nCerrando sistema...", flush=True)

finally:

    # Se actualiza el estado del monitor para indicar
    # que el programa dejo de ejecutarse.
    estado_monitor["estado"] = "DETENIDO"
    guardar_estado()

    # Se verifica si la camara sigue activa antes de detenerla.
    if camara.started:
        camara.stop()

    # Se liberan los recursos utilizados por la camara,
    # el puerto UART y OpenCV.
    camara.close()
    uart.close()
    cv2.destroyAllWindows()
