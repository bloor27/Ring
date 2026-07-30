import tkinter as tk
from tkinter import ttk, messagebox
from pycomm3 import LogixDriver
import threading
import time

# -----------------------------------------------------------------------
# Configuración de dispositivos: (etiqueta, ip, tag)
# -----------------------------------------------------------------------
DISPOSITIVOS = [
    ("PLC01", "10.59.108.13", "testBitRing"),
    ("PLC02", "10.59.108.14", "testBitRing"),
    ("PLC03", "10.59.108.18", "testBitRing"),
    ("PLC04", "10.59.108.20", "testBitRing"),
    ("PLC05", "10.59.108.22", "testBitRing"),
    ("RM01",  "10.59.108.10", "testBitRing"),
    ("GPM01 - SW1 Anillo1", "10.59.108.11", "testBitRing.0"),
    ("GPM01 - SW1 Anillo2", "10.59.108.11", "testBitRing.1"),
    ("GPM01 - SW2 Anillo1", "10.59.108.11", "testBitRing.2"),
    ("GPM01 - SW2 Anillo2", "10.59.108.11", "testBitRing.3"),
    ("GPM02", "10.59.108.12", "testBitRing"),
    ("GPM03", "10.59.108.16", "testBitRing"),
    ("UTI01", "10.59.108.15", "testBitRing"),
]

COLOR_OK = "#27ae60"
COLOR_ERR = "#c0392b"
COLOR_BUSY = "#e67e22"
COLOR_IDLE = "#7f8c8d"


class GestorConexiones:
    """
    Mantiene una conexión LogixDriver abierta por IP y la reutiliza.
    Evita reconectar (y re-descargar la lista de tags) en cada pulso,
    que es lo que realmente causaba la demora original.
    Un lock por IP evita que dos tags del mismo PLC escriban a la vez
    sobre la misma conexión.
    """

    def __init__(self):
        self._drivers = {}
        self._locks = {}
        self._locks_guard = threading.Lock()

    def _lock_para(self, ip):
        with self._locks_guard:
            if ip not in self._locks:
                self._locks[ip] = threading.Lock()
            return self._locks[ip]

    def escribir(self, ip, tag, valor):
        """Escribe un valor en un tag, abriendo/reutilizando la conexión al PLC."""
        lock = self._lock_para(ip)
        with lock:
            driver = self._drivers.get(ip)
            if driver is None or not driver.connected:
                driver = LogixDriver(ip)
                driver.open()
                self._drivers[ip] = driver
            return driver.write((tag, valor))

    def cerrar_todo(self):
        for driver in self._drivers.values():
            try:
                driver.close()
            except Exception:
                pass


class DispositivoFrame:
    """Widget individual con nombre, estado y botón de pulso."""

    def __init__(self, parent, app, nombre, ip, tag):
        self.app = app
        self.nombre = nombre
        self.ip = ip
        self.tag = tag
        self.en_ejecucion = False

        self.frame = ttk.Frame(parent, padding=10, relief="groove", borderwidth=1)

        ttk.Label(self.frame, text=nombre, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        ttk.Label(self.frame, text=f"{ip}  |  {tag}", font=("Segoe UI", 8), foreground="#666").pack(anchor="w")

        self.status_var = tk.StringVar(value="Listo")
        self.status_label = ttk.Label(self.frame, textvariable=self.status_var, foreground=COLOR_IDLE, font=("Segoe UI", 8))
        self.status_label.pack(anchor="w", pady=(2, 6))

        self.boton = ttk.Button(self.frame, text="Pulsar (1 → 0)", command=self.pulsar)
        self.boton.pack(fill="x")

    def grid(self, row, col):
        self.frame.grid(row=row, column=col, padx=8, pady=8, sticky="nsew")

    def _set_estado(self, texto, color):
        self.status_var.set(texto)
        self.status_label.configure(foreground=color)

    def pulsar(self):
        if self.en_ejecucion:
            return
        duracion_ms = self.app.obtener_duracion_ms()
        threading.Thread(target=self._worker, args=(duracion_ms,), daemon=True).start()

    def _worker(self, duracion_ms):
        self.en_ejecucion = True
        self.boton.configure(state="disabled")
        self._set_estado("Conectando...", COLOR_BUSY)
        try:
            r1 = self.app.conexiones.escribir(self.ip, self.tag, True)
            if r1.error:
                self._set_estado(f"Error al poner 1: {r1.error}", COLOR_ERR)
                return

            self._set_estado(f"En 1... esperando {duracion_ms} ms", COLOR_BUSY)
            time.sleep(duracion_ms / 1000.0)

            r0 = self.app.conexiones.escribir(self.ip, self.tag, False)
            if r0.error:
                self._set_estado(f"Error al volver a 0: {r0.error}", COLOR_ERR)
                return

            self._set_estado(f"OK — pulso completo ({duracion_ms} ms)", COLOR_OK)
        except Exception as e:
            self._set_estado(f"Sin conexión: {e}", COLOR_ERR)
        finally:
            self.boton.configure(state="normal")
            self.en_ejecucion = False


class App:
    def __init__(self, root):
        self.root = root
        self.conexiones = GestorConexiones()
        root.title("Control de Test Bit Ring - PLCs")
        root.geometry("980x560")
        root.configure(bg="#f4f6f8")
        root.protocol("WM_DELETE_WINDOW", self._al_cerrar)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TLabel", background="#f4f6f8")
        style.configure("TFrame", background="#ffffff")
        style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=6)

        header = ttk.Frame(root, padding=(15, 15, 15, 5))
        header.pack(fill="x")
        ttk.Label(header, text="Control de Test Bit Ring", font=("Segoe UI", 16, "bold"), background="#f4f6f8").pack(side="left")

        config_frame = ttk.Frame(header)
        config_frame.pack(side="right")
        ttk.Label(config_frame, text="Duración pulso (ms):", background="#f4f6f8").pack(side="left", padx=(0, 5))
        self.entry_duracion = ttk.Entry(config_frame, width=8)
        self.entry_duracion.insert(0, "1000")
        self.entry_duracion.pack(side="left")

        # Área con scroll para la grilla de dispositivos
        contenedor = ttk.Frame(root)
        contenedor.pack(fill="both", expand=True, padx=10, pady=10)

        canvas = tk.Canvas(contenedor, bg="#f4f6f8", highlightthickness=0)
        scrollbar = ttk.Scrollbar(contenedor, orient="vertical", command=canvas.yview)
        self.grid_frame = ttk.Frame(canvas)

        self.grid_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self._construir_grilla()

        pie = ttk.Frame(root, padding=(15, 5, 15, 10))
        pie.pack(fill="x")
        ttk.Label(pie, text="Cada botón escribe 1, espera el tiempo indicado y vuelve a escribir 0 automáticamente.",
                  font=("Segoe UI", 8), foreground="#888", background="#f4f6f8").pack(side="left")

    def _construir_grilla(self):
        columnas = 4
        for idx, (nombre, ip, tag) in enumerate(DISPOSITIVOS):
            fila, col = divmod(idx, columnas)
            widget = DispositivoFrame(self.grid_frame, self, nombre, ip, tag)
            widget.grid(fila, col)

        for c in range(columnas):
            self.grid_frame.columnconfigure(c, weight=1)

    def _al_cerrar(self):
        self.conexiones.cerrar_todo()
        self.root.destroy()

    def obtener_duracion_ms(self):
        try:
            valor = int(self.entry_duracion.get().strip())
            if valor <= 0:
                raise ValueError
            return valor
        except ValueError:
            messagebox.showerror("Error", "La duración del pulso debe ser un número entero positivo (ms).")
            return 1000


if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()
