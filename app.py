from flask import Flask, jsonify
from datetime import datetime
import json
import os
import time
import subprocess

app = Flask(_name_)

ARCHIVO_ESTADO = "/tmp/robot_vision_estado.json"


def leer_estado_vision():
    estado_inicial = {
        "estado": "SIN_INICIAR",
        "fps": 0,
        "ultimo_mensaje_esp32": "",
        "ultima_respuesta": "",
        "actualizado": 0
    }

    if not os.path.exists(ARCHIVO_ESTADO):
        return estado_inicial

    try:
        with open(ARCHIVO_ESTADO, "r") as archivo:
            datos = json.load(archivo)

        edad = time.time() - datos.get("actualizado", 0)

        if edad > 10:
            datos["estado"] = "SIN_ACTUALIZACION"

        return datos

    except (OSError, json.JSONDecodeError):
        return estado_inicial


def obtener_temperatura():
    try:
        resultado = subprocess.run(
            ["vcgencmd", "measure_temp"],
            capture_output=True,
            text=True,
            timeout=2
        )
        if resultado.returncode == 0:
            return resultado.stdout.strip().replace("temp=", "")
    except (OSError, subprocess.TimeoutExpired):
        pass

    return "No disponible"


def obtener_ram():
    try:
        resultado = subprocess.run(
            ["free", "-m"],
            capture_output=True,
            text=True,
            timeout=2,
            check=True
        )
        lineas = resultado.stdout.splitlines()

        for linea in lineas:
            if linea.startswith("Mem:"):
                partes = linea.split()
                total = int(partes[1])
                usada = int(partes[2])
                return {
                    "total_mb": total,
                    "usada_mb": usada,
                    "porcentaje": round(usada * 100 / total, 1)
                }
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass

    return {
        "total_mb": 0,
        "usada_mb": 0,
        "porcentaje": 0
    }


def obtener_tiempo_encendido():
    try:
        with open("/proc/uptime", "r") as archivo:
            segundos = int(float(archivo.read().split()[0]))

        horas, resto = divmod(segundos, 3600)
        minutos = resto // 60

        return f"{horas} h {minutos} min"
    except (OSError, ValueError, IndexError):
        return "No disponible"


@app.route("/")
def inicio():
    return """
<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Monitor de la araña</title>
  <style>
    body {
      font-family: Arial, sans-serif;
      background: #101820;
      color: white;
      margin: 0;
      padding: 18px;
    }
    h1 { text-align: center; }
    .subtitulo {
      text-align: center;
      color: #b8c7d1;
      margin-bottom: 22px;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 14px;
      max-width: 1000px;
      margin: auto;
    }
    .card {
      background: #1e303d;
      padding: 18px;
      border-radius: 14px;
      overflow-wrap: anywhere;
    }
    .card h2 {
      font-size: 17px;
      color: #9fc7df;
      margin-top: 0;
    }
    .valor {
      font-size: 22px;
      font-weight: bold;
      margin: 12px 0;
    }
    .detalle {
      color: #c2d0d8;
      font-size: 14px;
    }
    .ok { color: #55e69b; }
    .aviso { color: #ffd166; }
    .error { color: #ff7777; }
    footer {
      text-align: center;
      color: #91a3af;
      margin: 24px 0 8px;
      font-size: 13px;
    }
  </style>
</head>
<body>
  <h1>🕷️ Araña robótica</h1>
  <p class="subtitulo">Panel de supervisión en tiempo real</p>

  <div class="grid">
    <div class="card">
      <h2>🖥️ Raspberry Pi</h2>
      <div class="valor ok" id="servidor">● CONECTADO</div>
      <p class="detalle">Hora: <span id="hora">--:--:--</span></p>
      <p class="detalle">Temperatura: <span id="temperatura">--</span></p>
      <p class="detalle">RAM: <span id="ram">--</span></p>
      <p class="detalle">Encendido: <span id="uptime">--</span></p>
    </div>

    <div class="card">
      <h2>👁️ Visión artificial YOLO</h2>
      <div class="valor aviso" id="vision">SIN INICIAR</div>
      <p class="detalle">FPS: <span id="fps">0</span></p>
      <p class="detalle">Última actualización: <span id="actualizado">--</span></p>
    </div>

    <div class="card">
      <h2>📡 Comunicación ESP32-C6</h2>
      <p class="detalle">Último mensaje recibido:</p>
      <div class="valor" id="mensaje">Ninguno</div>
      <p class="detalle">Última respuesta enviada:</p>
      <div class="valor" id="respuesta">Ninguna</div>
    </div>
  </div>

  <footer>
    Actualización automática · <span id="refresco">Esperando datos...</span>
  </footer>

<script>
function texto(id, valor) {
  document.getElementById(id).textContent = valor;
}

function actualizar() {
  fetch('/api/estado')
    .then(r => {
      if (!r.ok) throw new Error('Error HTTP');
      return r.json();
    })
    .then(d => {
      texto('servidor', '● CONECTADO');
      document.getElementById('servidor').className = 'valor ok';
      texto('hora', d.hora);
      texto('temperatura', d.temperatura);
      texto('uptime', d.tiempo_encendido);

      if (d.ram && d.ram.total_mb > 0) {
        texto('ram', d.ram.usada_mb + ' / ' + d.ram.total_mb +
          ' MB (' + d.ram.porcentaje + '%)');
      } else {
        texto('ram', 'No disponible');
      }

      const v = d.vision || {};
      texto('vision', v.estado || 'SIN DATOS');
      texto('fps', v.fps ?? 0);
      texto('mensaje', v.ultimo_mensaje_esp32 || 'Ninguno');
      texto('respuesta', v.ultima_respuesta || 'Ninguna');

      if (v.actualizado) {
        texto('actualizado',
          new Date(v.actualizado * 1000).toLocaleTimeString());
      } else {
        texto('actualizado', 'Sin datos');
      }

      const estado = v.estado || '';
      const elemento = document.getElementById('vision');
      elemento.className = 'valor ' +
        (estado === 'BUSCANDO_MANZANA' ? 'ok' :
        (estado.includes('ERROR') || estado === 'SIN_ACTUALIZACION'
          ? 'error' : 'aviso'));

      texto('refresco', 'Actualizado correctamente');
    })
    .catch(() => {
      texto('servidor', '● SIN COMUNICACIÓN');
      document.getElementById('servidor').className = 'valor error';
      texto('refresco', 'No se pudo consultar el servidor');
    });
}

actualizar();
setInterval(actualizar, 1000);
</script>
</body>
</html>
"""


@app.route("/api/estado")
def estado():
    return jsonify(
        hora=datetime.now().strftime("%H:%M:%S"),
        temperatura=obtener_temperatura(),
        ram=obtener_ram(),
        tiempo_encendido=obtener_tiempo_encendido(),
        vision=leer_estado_vision()
    )


if _name_ == "_main_":
    app.run(host="0.0.0.0", port=8080)
