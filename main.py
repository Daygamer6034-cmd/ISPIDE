import ctypes
from operator import index
import os
import shlex
import socket
import re
import signal
import sys
import glob
from PySide6.QtWidgets import QCheckBox, QColorDialog, QCompleter, QAbstractItemView, QApplication, QDateEdit, QDialog, QDockWidget, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListView, QFileSystemModel,QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTabWidget,QTableWidget, QTableWidgetItem, QComboBox, QTimeEdit, QToolButton, QTreeView, QMenu, QVBoxLayout, QWidget, QScrollArea
from PySide6.QtCore import QFile, QDir, QStringListModel, Qt, QTimer, QUrl, QRegularExpression, QProcess, QEvent, QObject
from PySide6.QtUiTools import QUiLoader
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QTextCursor, QSyntaxHighlighter, QTextCharFormat, QColor, QFont, QPixmap, QIcon
from PySide6.QtWebEngineWidgets import QWebEngineView
import sqlite3
import shutil
from pathlib import Path

def resource_path(relative_path):
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)

def _runtime_registry_locations(runtime_name):
    if os.name != "nt":
        return []

    import winreg

    registry_roots = {
        "python": ((r"Software\Python\PythonCore", True),),
        "node": ((r"Software\Node.js", False),),
        "java": (
            (r"Software\JavaSoft\JDK", True),
            (r"Software\JavaSoft\JRE", True),
            (r"Software\Eclipse Adoptium\JDK", True),
            (r"Software\Eclipse Adoptium\JRE", True),
        ),
        "php": ((r"Software\PHP", True),),
    }
    value_names = {
        "python": ("", "ExecutablePath"),
        "node": ("InstallPath", ""),
        "java": ("JavaHome", "Path", ""),
        "php": ("InstallPath", "Path", ""),
    }
    locations = []

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for registry_path, enumerate_versions in registry_roots.get(runtime_name, ()):
            root_key = None
            for view in (
                winreg.KEY_WOW64_64KEY,
                winreg.KEY_WOW64_32KEY,
                0,
            ):
                try:
                    root_key = winreg.OpenKey(
                        hive, registry_path, 0, winreg.KEY_READ | view
                    )
                    break
                except OSError:
                    pass
            if root_key is None:
                continue

            with root_key:
                keys_to_read = [""]
                if enumerate_versions:
                    version_index = 0
                    while True:
                        try:
                            keys_to_read.append(winreg.EnumKey(root_key, version_index))
                        except OSError:
                            break
                        version_index += 1

                for subkey_name in keys_to_read:
                    try:
                        version_key = (
                            winreg.OpenKey(root_key, subkey_name)
                            if subkey_name
                            else root_key
                        )
                    except OSError:
                        continue

                    candidate_keys = [version_key]
                    if runtime_name == "python" and subkey_name:
                        try:
                            candidate_keys.append(
                                winreg.OpenKey(version_key, "InstallPath")
                            )
                        except OSError:
                            pass

                    try:
                        for candidate_key in candidate_keys:
                            try:
                                for value_name in value_names[runtime_name]:
                                    try:
                                        value, _ = winreg.QueryValueEx(
                                            candidate_key, value_name
                                        )
                                    except OSError:
                                        continue
                                    if isinstance(value, str) and value:
                                        locations.append(value)
                            finally:
                                if candidate_key is not version_key:
                                    candidate_key.Close()
                    finally:
                        if version_key is not root_key:
                            version_key.Close()

    return locations

def _runtime_search_patterns(runtime_name):
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    program_files = os.environ.get("ProgramFiles", "")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", "")
    roots = [root for root in (local_app_data, program_files, program_files_x86) if root]

    if runtime_name == "python":
        return [
            os.path.join(root, "Programs", "Python", "Python*", "python.exe")
            for root in roots
        ] + [
            os.path.join(root, "Python*", "python.exe")
            for root in (program_files, program_files_x86)
            if root
        ]
    if runtime_name == "node":
        return [
            os.path.join(root, "Programs", "nodejs", "node.exe")
            for root in (local_app_data,)
            if root
        ] + [
            os.path.join(root, "nodejs", "node.exe")
            for root in (program_files, program_files_x86)
            if root
        ]
    if runtime_name == "java":
        return [
            os.path.join(root, vendor, "*", "bin", "java.exe")
            for root in roots
            for vendor in ("Java", "Eclipse Adoptium", "Microsoft")
        ]
    if runtime_name == "php":
        return [
            os.path.join(root, "Programs", "PHP*", "php.exe")
            for root in roots
        ] + [
            os.path.join(root, "PHP*", "php.exe")
            for root in (program_files, program_files_x86)
            if root
        ] + [r"C:\php\php.exe"]
    return []

def find_installed_runtime(runtime_name: str, executable_name: str) -> str | None:
    executable_names: tuple[str, ...] = {
        "python": ("python.exe", "python3.exe"),
        "node": ("node.exe",),
        "java": ("java.exe",),
        "php": ("php.exe",),
    }.get(runtime_name, (executable_name,))

    for name in executable_names:
        executable = shutil.which(name)
        if executable:
            return executable

    locations = _runtime_registry_locations(runtime_name)
    locations.extend(
        candidate
        for pattern in _runtime_search_patterns(runtime_name)
        for candidate in glob.glob(pattern)
    )
    for location in locations:
        if os.path.isfile(location) and os.path.basename(location).lower() in {
            name.lower() for name in executable_names
        }:
            return location
        for name in executable_names:
            for relative_path in ("", "bin"):
                executable = os.path.join(location, relative_path, name)
                if os.path.isfile(executable):
                    return executable
    return None

def database_path(relative_path):
    if os.path.isabs(relative_path):
        return relative_path
    if not getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative_path)

    data_root = os.path.join(
        os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")),
        "ISPIDE",
    )
    destination = os.path.join(data_root, relative_path)
    if not os.path.exists(destination):
        source = resource_path(relative_path)
        if not os.path.isfile(source):
            raise FileNotFoundError(f"No se encontró la base de datos incluida: {source}")
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        shutil.copy2(source, destination)
    return destination

def initialize_databases():
    for relative_path in (
        "ISPIDE.db",
        os.path.join("bd_asistente", "ispide_asistente.db"),
        os.path.join("bd_extenciones", "ispide_html.db"),
        os.path.join("bd_extenciones", "ispide_js.db"),
        os.path.join("bd_extenciones", "ispide_py.db"),
    ):
        database_path(relative_path)

def load_webengine_view(window, object_name):
    widget = window.findChild(QWidget, object_name)
    if widget is None:
        raise RuntimeError(f"No se encontró el widget de vista previa: {object_name}")
    if isinstance(widget, QWebEngineView):
        return widget

    parent = widget.parentWidget()
    layout = parent.layout() if parent else None
    if layout is None:
        raise RuntimeError(f"No se encontró el layout de la vista previa: {object_name}")

    view = QWebEngineView(parent)
    view.setObjectName(object_name)
    view.setSizePolicy(widget.sizePolicy())
    view.setMinimumSize(widget.minimumSize())
    view.setMaximumSize(widget.maximumSize())
    if layout.replaceWidget(widget, view) is None:
        view.deleteLater()
        raise RuntimeError(f"No se pudo crear la vista previa: {object_name}")
    widget.deleteLater()
    return view

class ISPIDE(QObject):
    def __init__(self):
        super().__init__()
        try:
            mi_app_id = 'ISPIDE_1.2.0' # Un nombre único identificador
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(mi_app_id)
        except AttributeError:
            # Esto evita que falle si ejecutas el código en Linux o macOS
            pass
        #cargamos el archivo papu
        ui_path = resource_path(os.path.join("ui", "ISPIDE.ui"))
        ui_file = QFile(ui_path)
        if not ui_file.open(QFile.ReadOnly):
            raise FileNotFoundError(
                f"No se pudo abrir la interfaz: {ui_path}\n{ui_file.errorString()}"
            )

        loader=QUiLoader()
        loader.setWorkingDirectory(QDir(os.path.dirname(ui_path)))
        self.window=loader.load(ui_file)
        ui_file.close()
        if self.window is None:
            raise RuntimeError(f"No se pudo cargar la interfaz: {ui_path}")
        self._comandos_extensiones_cache = {}

        self.model = QFileSystemModel()
        self._directorio_proyecto_actual = None
        #----------------------------------    Navegador de Archivos   ----------------------------------
        self.navegador_de_archivos=self.window.findChild(QTreeView, "NavegadorArchivosTreeView")
        self.configuracion_inicial_navegador_de_archivos()
        self.abrir_proyecto_action=self.window.findChild(QAction, "AbrirProyectoAction")
        self.abrir_archivo_action=self.window.findChild(QAction, "AbrirArchivoAction")
        self.abrir_proyecto_action.triggered.connect(self.abrir_en_navegador_de_archivos)
        self.abrir_archivo_action.triggered.connect(self.abrir_en_navegador_de_archivos)
        self.establecer_carpeta_predeterminada_action=self.window.findChild(QAction, "EstablecerCarpetaInicialAction")
        self.establecer_carpeta_predeterminada_action.triggered.connect(self.establecer_carpeta_predeterminada)
        self.eliminar_carpeta_predeterminada_action=self.window.findChild(QAction, "EliminarCarpetaInicialAction")
        self.eliminar_carpeta_predeterminada_action.triggered.connect(self.eliminar_carpeta_predeterminada)
        self.cargar_carpeta_predeterminada()
        self.crear_nuevo_proyecto_action=self.window.findChild(QAction, "NuevoProyectoAction")
        self.crear_nuevo_proyecto_action.triggered.connect(self.crear_nuevo_proyecto)
        self.mostrar_navegador_de_archivos_action=self.window.findChild(QAction, "MostrarNavegadorArchivosAction")
        self.mostrar_navegador_de_archivos_action.triggered.connect(self.mostrar_navegador_de_archivos)
        self.navegador_de_archivos.setContextMenuPolicy(Qt.CustomContextMenu)
        self.navegador_de_archivos.customContextMenuRequested.connect(self.mostrar_menucontextual_navegador_de_archivos)

        #----------------------------------   Editor de Codigo   ----------------------------------
        self.editor_de_codigo_tab=self.window.findChild(QTabWidget, "EditorTextoTab")
        self.editor_de_codigo_tab.setTabsClosable(True)
        self.editor_de_codigo_tab.tabCloseRequested.connect(self.cerrar_pestana)
        self.navegador_de_archivos.doubleClicked.connect(self.abrir_archivo_en_el_editor_de_codigo)
        self.configurar_atajos_de_teclado()
        self.guardar_archivo_action=self.window.findChild(QAction, "GuardarAction")
        self.guardar_archivo_action.triggered.connect(self.guardar_archivo_actual)
        self.preview_web = load_webengine_view(self.window, "PreviewWebEngineView")
        self.timer_preview = QTimer()
        self.timer_preview.setSingleShot(True)
        self.timer_preview.setInterval(300)  # Espera 300 ms tras dejar de teclear
        self.timer_preview.timeout.connect(self.actualizar_preview_web)
        self.editor_de_codigo_tab.currentChanged.connect(self.ejecutar_guardado_y_preview)
        self.ultimo_html_codigo = ""
        self.ultimo_html_url_base = None
        self._preview_url_pendiente = None
        self._salida_preview_pendiente = ""
        self.mostrar_vista_previa_web_action=self.window.findChild(QAction, "MostrarVistaPreviaAction")
        self.mostrar_vista_previa_web_action.triggered.connect(self.mostrar_vista_previa_web)
        self.mostrar_enumeracion_de_lineas_action=self.window.findChild(QAction, "MostrarNumerosLineasAction")
        self.ocultar_enumeracion_de_lineas_action=self.window.findChild(QAction, "OcultarNumerosLineasAction")
        self.mostrar_enumeracion_de_lineas_action.triggered.connect(lambda: self.establecer_visibilidad_lineas(True))
        self.ocultar_enumeracion_de_lineas_action.triggered.connect(lambda: self.establecer_visibilidad_lineas(False))
        self.guardar_todos_archivos_action=self.window.findChild(QAction, "GuardarTodoAction")
        self.guardar_todos_archivos_action.triggered.connect(self.guardar_todos_los_archivos_actuales)

        #---------------------------------- Asistente Inteligente   ----------------------------------
        self.asistente_widget= self.window.findChild(QAction, "MostrarAsistenteAction")
        self.asistente_widget.triggered.connect(self.mostrar_asistente_inteligente)
        self.widget_formulario_html= self.window.findChild(QWidget, "FormularioWidget")
        self.widget_formulario_css= self.window.findChild(QWidget, "FormularioWidget_2")
        self.widget_formulario_js= self.window.findChild(QWidget, "FormularioWidget_3")
        self.nombre_line_edit = self.window.findChild(QLineEdit, "NombreLineEdit")
        self.objeto_select_combo_box = self.window.findChild(QComboBox, "ObjetoSelectComboBox")
        self.cargar_objetos_en_combobox()
        if self.objeto_select_combo_box:
            self.objeto_select_combo_box.currentIndexChanged.connect(self.on_objeto_seleccionado)
        self.codigo_html_plain_text_edit = self.window.findChild(QPlainTextEdit, "CodigoHtmlPlainTextEdit")
        self.codigo_css_plain_text_edit = self.window.findChild(QPlainTextEdit, "CodigoCssPlainTextEdit")
        self.codigo_js_plain_text_edit = self.window.findChild(QPlainTextEdit, "CodigoJsPlainTextEdit")
        self.preview_web_widget = load_webengine_view(self.window, "FrameWebEngineView")
        for editor in (
            self.codigo_html_plain_text_edit,
            self.codigo_css_plain_text_edit,
            self.codigo_js_plain_text_edit,
        ):
            editor.textChanged.connect(self.actualizar_preview_asistente)
        self.FinalizarConstruccionPushButton = self.window.findChild(QPushButton, "FinalizarConstruccionPushButton")
        self.FinalizarConstruccionPushButton.clicked.connect(self.finalizar_construccion)
        self.on_objeto_seleccionado(self.objeto_select_combo_box.currentIndex())
        #----------------------------------    Consola   ----------------------------------
        self.consola_text_edit = self.window.findChild(QPlainTextEdit, "ConsolaTextEdit")
        self.consola_estado_label = self.window.findChild(QLabel, "ConsolaEstadoLabel")
        self.directorio_consola_label = self.window.findChild(
            QLabel, "DirectorioConsolaLabel"
        )
        self.consola_text_edit.document().setMaximumBlockCount(5000)
        self.consola_text_edit.setToolTip(
            "Terminal interactiva. Escribe un comando y presiona Enter."
        )
        self.boton_ejecutar_consola = self.window.findChild(QToolButton, "EjecutarBtn")
        self.boton_ejecutar_consola.setIcon(QIcon(resource_path(os.path.join("iconos", "correr1.png"))))
        self.boton_ejecutar_consola.setToolTip(
            "Ejecutar el archivo de la pestaña actual (F5)"
        )
        self.boton_terminar_consola = self.window.findChild(QToolButton, "TerminarBtn")
        self.boton_terminar_consola.setIcon(QIcon(resource_path(os.path.join("iconos", "correr2.png"))))
        self.boton_terminar_consola.setToolTip("Interrumpir el proceso activo (Ctrl+C)")
        self.boton_limpiar_consola = self.window.findChild(QToolButton, "LimpiarBtn")
        self.boton_limpiar_consola.setIcon(QIcon(resource_path(os.path.join("iconos", "limpieza.png"))))
        self.boton_limpiar_consola.setToolTip("Limpiar la salida (Ctrl+L)")
        self.proceso_consola = QProcess(self.window)
        self._consola_interrumpiendo = False
        self.proceso_consola.started.connect(self._mostrar_preview_pendiente)
        self.proceso_shell_consola = QProcess(self.window)
        self.proceso_shell_consola.readyReadStandardOutput.connect(
            self.manejar_salida_shell_consola
        )
        self.proceso_shell_consola.readyReadStandardError.connect(
            self.manejar_error_shell_consola
        )
        self.proceso_shell_consola.finished.connect(
            self.shell_consola_finalizado
        )
        self.proceso_shell_consola.errorOccurred.connect(
            self.manejar_error_inicio_shell_consola
        )
        self.proceso_terminar_shell = QProcess(self.window)
        self.proceso_terminar_shell.finished.connect(
            self.terminacion_shell_finalizada
        )
        self.proceso_terminar_shell.errorOccurred.connect(
            self.manejar_error_terminacion_shell
        )
        self.consola_widget= self.window.findChild(QAction, "MostrarConsolaAction")
        self.consola_widget.triggered.connect(self.mostrar_consola)

        self._shell_consola_interrumpiendo = False
        self._shell_consola_activo = False
        self._shell_consola_salida_pendiente = ""
        self._shell_consola_marcador_prompt = "__ISPIDE_PROMPT__"
        self._shell_consola_grupo_propio = False
        self._consola_cerrando = False
        self._consola_inicio_entrada = 0
        self._consola_historial = []
        self._consola_historial_posicion = 0
        self._consola_historial_borrador = ""
        self._consola_directorio_inicial = os.getcwd()
        self._consola_ultimo_prompt = ""
        self.proceso_consola.readyReadStandardOutput.connect(self.manejar_salida_stdout)
        self.proceso_consola.readyReadStandardError.connect(self.manejar_salida_stderr)
        self.proceso_consola.finished.connect(self.proceso_finalizado)
        self.proceso_consola.started.connect(self._activar_atajo_interrupcion_consola)
        self.proceso_consola.errorOccurred.connect(self.manejar_error_proceso_consola)
        self.window.installEventFilter(self)
        app = QApplication.instance()
        if app:
            app.aboutToQuit.connect(self._cerrar_procesos_consola)
        if self.consola_text_edit:
            self.consola_text_edit.setUndoRedoEnabled(False)
            self.consola_text_edit.installEventFilter(self)
            self.atajo_interrumpir_consola = QShortcut(
                QKeySequence("Ctrl+C"), self.consola_text_edit
            )
            self.atajo_interrumpir_consola.setContext(Qt.WidgetWithChildrenShortcut)
            self.atajo_interrumpir_consola.setEnabled(False)
            self.atajo_interrumpir_consola.activated.connect(
                self.interrumpir_o_copiar_consola
            )
            self.atajo_limpiar_consola = QShortcut(
                QKeySequence("Ctrl+L"), self.consola_text_edit
            )
            self.atajo_limpiar_consola.setContext(Qt.WidgetWithChildrenShortcut)
            self.atajo_limpiar_consola.activated.connect(self.limpiar_consola)
        if self.boton_ejecutar_consola:
            self.boton_ejecutar_consola.clicked.connect(self.ejecutar_en_consola)
        if self.boton_terminar_consola:
            self.boton_terminar_consola.clicked.connect(self.terminar_ejecucion_consola)
        if self.boton_limpiar_consola:
            self.boton_limpiar_consola.clicked.connect(self.limpiar_consola)
        self.atajo_ejecutar_consola = QShortcut(
            QKeySequence("F5"), self.window
        )
        self.atajo_ejecutar_consola.activated.connect(self.ejecutar_en_consola)
        directorio_proyecto = self.model.rootPath()
        if os.path.isdir(directorio_proyecto):
            self._consola_directorio_inicial = directorio_proyecto
        self._actualizar_etiqueta_directorio_consola(
            self._consola_directorio_inicial
        )
        self._iniciar_shell_consola()

    #----------------------------------    Navegador de Archivos   ----------------------------------
    def configuracion_inicial_navegador_de_archivos(self):
        # Configurar el modelo del sistema de archivos
        self.model.setRootPath(os.path.expanduser("C:\\"))  # Establecer la ruta raíz como el directorio del usuario
        self.navegador_de_archivos.setModel(self.model)
        self.navegador_de_archivos.hideColumn(1)  # Ocultar la columna de tamaño
        self.navegador_de_archivos.hideColumn(2)  # Ocultar la columna de tipo
        self.navegador_de_archivos.hideColumn(3)  # Ocultar la columna de fecha de modificación
        self.navegador_de_archivos.setHeaderHidden(True)

    def abrir_en_navegador_de_archivos(self):
        archivo_seleccionado = QFileDialog.getExistingDirectory(self.window, "Selecciona tu archivo / carpeta")
        if archivo_seleccionado:
            self.model.setRootPath(archivo_seleccionado)
            self.navegador_de_archivos.setRootIndex(self.model.index(archivo_seleccionado))
            self._directorio_proyecto_actual = archivo_seleccionado
            self._actualizar_directorio_consola(archivo_seleccionado)

    def establecer_carpeta_predeterminada(self):
        db_path = database_path("ISPIDE.db")

        archivo_seleccionado = QFileDialog.getExistingDirectory(self.window, "Selecciona tu archivo / carpeta")
        if archivo_seleccionado:
            conexion = sqlite3.connect(db_path)
            cursor = conexion.cursor()
            cursor.execute("UPDATE carpeta_predeterminada SET carpeta = ?",(archivo_seleccionado,))
            conexion.commit()
            self.model.setRootPath(archivo_seleccionado)
            self.navegador_de_archivos.setRootIndex(self.model.index(archivo_seleccionado))
            self._directorio_proyecto_actual = archivo_seleccionado
            self._actualizar_directorio_consola(archivo_seleccionado)
        conexion.close()
    def eliminar_carpeta_predeterminada(self):
        db_path = database_path("ISPIDE.db")
        
        conexion = sqlite3.connect(db_path)
        cursor = conexion.cursor()
        cursor.execute("UPDATE carpeta_predeterminada SET carpeta = ?",("",))
        conexion.commit()
        self.model.setRootPath("")
        self.navegador_de_archivos.setRootIndex(self.model.index(""))
        self._directorio_proyecto_actual = None
        conexion.close()

    def cargar_carpeta_predeterminada(self):
        db_path = database_path("ISPIDE.db")

        conexion = sqlite3.connect(db_path)
        cursor = conexion.cursor()
        cursor.execute("SELECT carpeta FROM carpeta_predeterminada")
        resultado = cursor.fetchone()
        directorio = resultado[0] if resultado and resultado[0] else ""
        if directorio and os.path.isdir(directorio):
            self._directorio_proyecto_actual = directorio
        self.model.setRootPath(directorio)
        self.navegador_de_archivos.setRootIndex(self.model.index(directorio))
        conexion.close()

    def crear_nuevo_proyecto(self):
        archivo_seleccionado = QFileDialog.getExistingDirectory(self.window, "Selecciona donde estara tu proyecto")
        if archivo_seleccionado:
            nombre_proyecto, ok =QInputDialog.getText(self.window, "Nombre del Proyecto", "Ingresa el Nombre de tu Nuevo Proyecto:")
            if not ok or not nombre_proyecto:
                return
            ruta_nuevo_proyecto=os.path.join(archivo_seleccionado, nombre_proyecto)
            os.makedirs(ruta_nuevo_proyecto, exist_ok=True)
            os.makedirs(os.path.join(ruta_nuevo_proyecto, "recursos"), exist_ok=True)
            archivos_y_contenido={
            "README.md":"# "+nombre_proyecto+"\n\nEste es el archivo README de tu proyecto.\n\nAgrega aquí la descripción de tu proyecto, instrucciones de uso, dependencias y cualquier otra información relevante.",
            "index.html":"""<!DOCTYPE html>\n<html lang="es">\n    <head>\n        <title>"""+nombre_proyecto+"""</title>\n        <meta charset="UTF-8">\n        <link rel="stylesheet" href="style.css">\n    </head>\n    <body>\n        <h1>pagina</h1>\n        <script src="script.js"></script>\n    </body>\n</html>""",
            "style.css":"""body{\n    background-color: #0f172a;\n    color: #f8fafc;\n    font-family: Consolas;\n}""",
            "script.js":"// Archivo de JavaScript\n\nconsole.log('Bienvenido a "+nombre_proyecto+"');\n\n// Agrega aquí tu código JavaScript"
            }
            for nombre_archivo, texto in archivos_y_contenido.items():
                ruta_archivo_completa=os.path.join(ruta_nuevo_proyecto, nombre_archivo)
                with open(ruta_archivo_completa, "w", encoding="utf-8") as archivo:
                    archivo.write(texto)
            self.model.setRootPath(ruta_nuevo_proyecto)
            self.navegador_de_archivos.setRootIndex(self.model.index(ruta_nuevo_proyecto))
            self._directorio_proyecto_actual = ruta_nuevo_proyecto
            self._actualizar_directorio_consola(ruta_nuevo_proyecto)

    def mostrar_navegador_de_archivos(self):
        dock_navegador = self.window.findChild(QDockWidget, "NavegadorArchivosWidget")
        if dock_navegador:
            dock_navegador.show() 
            dock_navegador.raise_()

    def mostrar_menucontextual_navegador_de_archivos(self, posicion):
        model = self.navegador_de_archivos.model()
        index=self.navegador_de_archivos.indexAt(posicion)
        menu=QMenu(self.window)
        accion_nuevo_archivo=menu.addAction("Nuevo Archivo")
        accion_nueva_carpeta=menu.addAction("Nueva Carpeta")
        menu.addSeparator()
        if index.isValid():
            accion_abrir=menu.addAction("Abrir")
            accion_renombrar=menu.addAction("Renombrar")
            accion_eliminar=menu.addAction("Eliminar")
        else:
            accion_abrir=None
            accion_renombrar=None
            accion_eliminar=None
        accion_seleccionada=menu.exec(self.navegador_de_archivos.viewport().mapToGlobal(posicion))
        ruta_seleccionada = model.filePath(index) if (index.isValid()) else (model.fileInfo(index).absoluteDir().path() if index.isValid() else model.rootPath())
        if accion_seleccionada == accion_nuevo_archivo:
            self.crear_archivo(ruta_seleccionada)
        elif accion_seleccionada == accion_nueva_carpeta:
            self.crear_carpeta(ruta_seleccionada)
        elif accion_seleccionada == accion_abrir:
            self.abrir_elemento(ruta_seleccionada)
        elif accion_seleccionada == accion_renombrar:
            self.renombrar_elemento(ruta_seleccionada)
        elif accion_seleccionada == accion_eliminar:
            self.eliminar_elemento(ruta_seleccionada)

    def obtener_directorio_padre_o_actual(self, ruta):
        return ruta if os.path.isdir(ruta) else os.path.dirname(ruta)

    def crear_archivo(self, ruta_destino):
        dir_padre=self.obtener_directorio_padre_o_actual(ruta_destino)
        nombre, ok=QInputDialog.getText(self.window, "Nuevo Archivo","Ingresa Nombre Del Nuevo Archivo:")
        if ok and nombre.strip():
            ruta_completa=os.path.join(dir_padre, nombre.strip())
            if not os.path.exists(ruta_completa):
                with open(ruta_completa, "w", encoding="utf-8") as f:
                    f.write("")
            else:
                QMessageBox.warning(self.window, "Error", "El archivo ya existe.")

    def crear_carpeta(self, ruta_destino):
        dir_padre=self.obtener_directorio_padre_o_actual(ruta_destino)
        nombre, ok=QInputDialog.getText(self.window, "Nueva Carpeta","Nombre de la Nueva Carpeta:")
        if ok and nombre.strip():
            ruta_completa=os.path.join(dir_padre, nombre.strip())
            os.makedirs(ruta_completa, exist_ok=True)

    def abrir_elemento(self, ruta_actual):
        if os.path.isfile(ruta_actual):
            self.abrir_archivo_en_tab(ruta_actual)
        elif os.path.isdir(ruta_actual):
            self.model.setRootPath(ruta_actual)
            self.navegador_de_archivos.setRootIndex(self.model.index(ruta_actual))
            self._directorio_proyecto_actual = ruta_actual
            self._actualizar_directorio_consola(ruta_actual)
    def renombrar_elemento(self, ruta_actual):
        nombre_viejo=os.path.basename(ruta_actual)
        dir_padre=os.path.dirname(ruta_actual)
        nuevo_nombre, ok=QInputDialog.getText(self.window, "Renombrar", "Nuevo Nombre:", text=nombre_viejo)
        if ok and nuevo_nombre.strip():
            nueva_ruta=os.path.join(dir_padre, nuevo_nombre.strip())
            try:
                os.rename(ruta_actual, nueva_ruta)
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo renombrar: {e}")
    def eliminar_elemento(self, ruta_actual):
        nombre=os.path.basename(ruta_actual)
        respuesta=QMessageBox.question(self.window, "Eliminar", f"Estas Seguro de Querer Eliminar {nombre}?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if respuesta==QMessageBox.Yes:
            try:
                if os.path.isdir(ruta_actual):
                    shutil.rmtree(ruta_actual)
                else:
                    os.remove(ruta_actual)
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo eliminar: {e}")

    #----------------------------------   Editor de Codigo   ----------------------------------
    def abrir_archivo_en_el_editor_de_codigo(self, index):
        ruta_archivo=self.model.filePath(index)
        if os.path.isfile(ruta_archivo):
            self.abrir_archivo_en_tab(ruta_archivo)

    def abrir_archivo_en_tab(self, ruta_archivo):
        for i in range (self.editor_de_codigo_tab.count()):
            editor=self.editor_de_codigo_tab.widget(i)
            if hasattr(editor, "ruta_archivo") and editor.ruta_archivo==ruta_archivo:
                self.editor_de_codigo_tab.setCurrentIndex(i)
                return
        ext = os.path.splitext(ruta_archivo)[1].lower()
        nombre_archivo = os.path.basename(ruta_archivo)
        #Abrir imagenes
        if ext in [".png",".jpg",".jpeg",".gif",".bmp",".svg",".ico",".webp"]:
            nuevo_widget = self.crear_visor_imagen(ruta_archivo)
            if nuevo_widget:
                indice = self.editor_de_codigo_tab.addTab(nuevo_widget, nombre_archivo)
                self.editor_de_codigo_tab.setCurrentIndex(indice)
            return
        #Abrir bases de datos SQLite
        elif ext in [".db",".sqlite",".sqlite3"]:
            nuevo_widget = self.crear_visor_sqlite(ruta_archivo)
            if nuevo_widget:
                indice = self.editor_de_codigo_tab.addTab(nuevo_widget, nombre_archivo)
                self.editor_de_codigo_tab.setCurrentIndex(indice)
            return
        try:
            with open(ruta_archivo,"r",encoding="utf-8") as f:
                contenido=f.read()
        except Exception as e:
            QMessageBox.warning(self.window, "Error", f"No se pudo abrir el archivo: {e}")
            return
        nuevo_editor= QPlainTextEdit()
        nuevo_editor.setPlainText(contenido)
        self.aplicar_resaltado_sintaxis(nuevo_editor,ruta_archivo)
        self.configurar_autocompletado(nuevo_editor)
        self.configurar_eventos_teclado(nuevo_editor)
        nuevo_editor.ruta_archivo=ruta_archivo
        nuevo_editor.setWindowTitle(os.path.basename(ruta_archivo))
        nuevo_editor.textChanged.connect(self.timer_preview.start)
        nombre_archivo = os.path.basename(ruta_archivo)
        indice = self.editor_de_codigo_tab.addTab(nuevo_editor, nombre_archivo)
        self.editor_de_codigo_tab.setCurrentIndex(indice)
        self.aplicar_margen_lineas(nuevo_editor, True)

    def configurar_atajos_de_teclado(self):
        # Atajo para guardar archivo (Ctrl+S)
        guardar_atajo = QShortcut(QKeySequence("Ctrl+S"), self.window)
        guardar_atajo.activated.connect(self.guardar_archivo_actual)

        guardar_todo_atajo = QShortcut(QKeySequence("Ctrl+Shift+S"), self.window)
        guardar_todo_atajo.activated.connect(self.guardar_todos_los_archivos_actuales)

    def guardar_archivo_actual(self):
        editor_actual =self.editor_de_codigo_tab.currentWidget()
        if editor_actual and hasattr(editor_actual, "ruta_archivo"):
            contenido = editor_actual.toPlainText()
            try:
                with open(editor_actual.ruta_archivo, "w", encoding="utf-8") as f:
                    f.write(contenido)
                QMessageBox.information(self.window, "Guardado", "Archivo guardado exitosamente.")
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo guardar el archivo: {e}")

    def actualizar_preview_web(self):
        editor_actual = self.editor_de_codigo_tab.currentWidget()
        if not editor_actual or not hasattr(self, "preview_web") or not self.preview_web:
            return
        ruta= getattr(editor_actual, "ruta_archivo", "").lower()

        if ruta.endswith(".html") or ruta == "":
            self.ultimo_html_codigo = editor_actual.toPlainText()
            
            if ruta:
                self.ultimo_html_url_base = QUrl.fromLocalFile(editor_actual.ruta_archivo)
                self.preview_web.setHtml(self.ultimo_html_codigo, self.ultimo_html_url_base)
            else:
                self.ultimo_html_url_base = None
                self.preview_web.setHtml(self.ultimo_html_codigo)
        else:
            # Si tenemos un HTML guardado en memoria, lo volvemos a mostrar
            if self.ultimo_html_codigo:
                if self.ultimo_html_url_base:
                    self.preview_web.setHtml(self.ultimo_html_codigo, self.ultimo_html_url_base)
                    self.preview_web.reload()
                else:
                    self.preview_web.setHtml(self.ultimo_html_codigo)

    def ejecutar_guardado_y_preview(self):
        if isinstance(self.editor_de_codigo_tab.currentWidget(), QPlainTextEdit):
            # Intentar auto-guardar el archivo activo de forma silenciosa
            editor_actual = self.editor_de_codigo_tab.currentWidget()
            if editor_actual and hasattr(editor_actual, "ruta_archivo") and editor_actual.ruta_archivo:
                contenido = editor_actual.toPlainText()
                try:
                    with open(editor_actual.ruta_archivo, "w", encoding="utf-8") as f:
                        f.write(contenido)
                    # Opcional: puedes poner un print de debug en consola si deseas
                    # print(f"Auto-guardado: {os.path.basename(editor_actual.ruta_archivo)}")
                except Exception as e:
                    print(f"Error en auto-guardado: {e}")

            # Actualizar la vista previa en el navegador
            self.actualizar_preview_web()

    def mostrar_vista_previa_web(self):
        dock_navegador = self.window.findChild(QDockWidget, "PreviewWebWidget")
        if dock_navegador:
            dock_navegador.show() 
            dock_navegador.raise_()

    def _mostrar_url_en_preview(self, url):
        if not self.preview_web:
            return
        self.preview_web.setUrl(url)
        self.mostrar_vista_previa_web()

    def _mostrar_preview_pendiente(self):
        if self._preview_url_pendiente:
            url = self._preview_url_pendiente
            self._preview_url_pendiente = None
            QTimer.singleShot(
                500, lambda url=url: self._mostrar_url_en_preview(url)
            )

    def _buscar_html_relacionado(self, ruta_archivo):
        directorio = os.path.dirname(ruta_archivo)
        nombres = os.listdir(directorio)
        paginas = [
            os.path.join(directorio, nombre)
            for nombre in nombres
            if os.path.isfile(os.path.join(directorio, nombre))
            and os.path.splitext(nombre)[1].lower() in (".html", ".htm")
        ]
        paginas.sort(
            key=lambda ruta: (
                os.path.basename(ruta).lower() not in ("index.html", "index.htm"),
                os.path.basename(ruta).lower(),
            )
        )
        return paginas[0] if paginas else None

    def _mostrar_preview_archivo(self, ruta_archivo):
        self._mostrar_url_en_preview(QUrl.fromLocalFile(ruta_archivo))
        self._actualizar_estado_consola(
            f"Vista previa: {os.path.basename(ruta_archivo)}"
        )
        self._escribir_en_consola(
            f"\nVista previa abierta: {ruta_archivo}\n", "success"
        )

    def _iniciar_preview_php(self, ruta_archivo):
        ejecutable = find_installed_runtime("php", "php.exe")
        if not ejecutable:
            self._actualizar_estado_consola("PHP no está disponible")
            self._escribir_en_consola(
                "No se encontró PHP instalado en PATH ni en las ubicaciones habituales; no se puede iniciar la vista previa.\n",
                "stderr",
            )
            return False

        try:
            with socket.socket() as servidor:
                servidor.bind(("127.0.0.1", 0))
                puerto = servidor.getsockname()[1]
        except OSError as error:
            self._escribir_en_consola(
                f"No se pudo reservar un puerto para la vista PHP: {error}\n",
                "stderr",
            )
            return False

        url = QUrl(
            f"http://127.0.0.1:{puerto}/"
            f"{QUrl.toPercentEncoding(os.path.basename(ruta_archivo)).data().decode('ascii')}"
        )
        self._preview_url_pendiente = url
        directorio = os.path.dirname(ruta_archivo)
        self.proceso_consola.setWorkingDirectory(directorio)
        self.proceso_consola.start(
            ejecutable,
            ["-S", f"127.0.0.1:{puerto}", "-t", directorio],
        )
        self._actualizar_estado_consola("Iniciando servidor PHP local...")
        self._escribir_en_consola(
            f"\n>>> Vista previa PHP: {ruta_archivo}\n"
            f"Servidor local: http://127.0.0.1:{puerto}\n",
            "command",
        )
        return True

    def _detectar_url_servidor_local(self, texto):
        self._salida_preview_pendiente = (
            self._salida_preview_pendiente + texto
        )[-4000:]
        coincidencia = re.search(
            r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])"
            r"(?::\d+)?(?:/[^\s\"'<>]*)?",
            self._salida_preview_pendiente,
            re.IGNORECASE,
        )
        if coincidencia:
            url = coincidencia.group(0).replace("0.0.0.0", "127.0.0.1")
        else:
            puerto_java = re.search(
                r"(?:Tomcat|Netty|Undertow) started on port\(s\):\s*(\d+)"
                r"(?:\s+\((https?)\))?",
                self._salida_preview_pendiente,
                re.IGNORECASE,
            )
            if not puerto_java:
                return
            protocolo = (puerto_java.group(2) or "http").lower()
            url = f"{protocolo}://127.0.0.1:{puerto_java.group(1)}"
        self._mostrar_url_en_preview(QUrl(url))
        self._actualizar_estado_consola("Servidor web abierto en la vista previa")
        self._escribir_en_consola(
            f"\nVista previa del servidor: {url}\n", "success"
        )
        self._salida_preview_pendiente = ""

    def configuracion_acciones_lineas(self):
        action_mostrar = self.mostrar_enumeracion_de_lineas_action
        action_ocultar = self.ocultar_enumeracion_de_lineas_action
        if action_mostrar:
            action_mostrar.triggered.connect(lambda: self.establecer_visibilidad_lineas(True))

        if action_ocultar:
            # Enviar False para ocultar
            action_ocultar.triggered.connect(lambda: self.establecer_visibilidad_lineas(False))

    def establecer_visibilidad_lineas(self, visible: bool):
        for i in range(self.editor_de_codigo_tab.count()):
            editor = self.editor_de_codigo_tab.widget(i)
            self.aplicar_margen_lineas(editor, visible)

    def aplicar_margen_lineas(self, editor, visible: bool):
        if not editor or not isinstance(editor, QPlainTextEdit):
            return
        # Si aún no existe el widget del margen para este editor, lo creamos dinámicamente
        if not hasattr(editor, "margen_lineas_widget"):
            margen_widget = QWidget(editor)
            margen_widget.setStyleSheet("background-color: #1e293b;")
            margen_widget.paintEvent = lambda event: self.pintar_numeros_linea(editor, margen_widget, event)
            editor.margen_lineas_widget = margen_widget
            # Ajustar la posición del margen cuando el editor cambie de tamaño o se desplace el texto
            editor.updateRequest.connect(lambda rect, dy: editor.margen_lineas_widget.update())
            # Guardar el resizeEvent original para no perder su comportamiento
            resize_original = editor.resizeEvent
            def resize_con_margen(event):
                resize_original(event)
                cr = editor.contentsRect()
                editor.margen_lineas_widget.setGeometry(cr.left(), cr.top(), 40, cr.height())
            editor.resizeEvent = resize_con_margen
        if visible:
            editor.setViewportMargins(40, 0, 0, 0)
            cr = editor.contentsRect()
            editor.margen_lineas_widget.setGeometry(cr.left(), cr.top(), 40, cr.height())
            editor.margen_lineas_widget.show()
        else:
            editor.setViewportMargins(0, 0, 0, 0)
            editor.margen_lineas_widget.hide()
        editor.viewport().update()

    def pintar_numeros_linea(self, editor, margen_widget, event):
        from PySide6.QtGui import QPainter, QColor

        painter = QPainter(margen_widget)
        painter.fillRect(event.rect(), QColor("#1e293b"))  # Color del fondo del margen

        block = editor.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top())
        bottom = top + int(editor.blockBoundingRect(block).height())

        painter.setPen(QColor("#7f8da1"))  # Color de los números

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                numero_str = str(block_number + 1)
                painter.drawText(0, top, 32, editor.fontMetrics().height(), Qt.AlignRight, numero_str)

            block = block.next()
            top = bottom
            bottom = top + int(editor.blockBoundingRect(block).height())
            block_number += 1

        painter.end()

    def guardar_todos_los_archivos_actuales(self):
        archivos_guardados = 0
        for i in range(self.editor_de_codigo_tab.count()):
            editor = self.editor_de_codigo_tab.widget(i)
            if editor and hasattr(editor, "ruta_archivo") and editor.ruta_archivo:
                contenido = editor.toPlainText()
                try:
                    with open(editor.ruta_archivo, "w", encoding="utf-8") as f:
                        f.write(contenido)
                    archivos_guardados += 1
                except Exception as e:
                    print(f"Error al guardar {editor.ruta_archivo}: {e}")
        if archivos_guardados > 0:
            QMessageBox.information(
                self.window, 
                "Guardar Todo", 
                f"Se guardaron correctamente {archivos_guardados} archivo(s)."
            )

    def configurar_eventos_teclado(self, editor):
        evento_tecla_original = editor.keyPressEvent

        def actualizar_autocompletado():
            completer = getattr(editor, "completer", None)
            if not completer:
                return

            cursor = editor.textCursor()
            cursor.select(QTextCursor.WordUnderCursor)
            prefijo = cursor.selectedText()
            if len(prefijo) < 2:
                completer.popup().hide()
                return

            sugerencias = set()
            if hasattr(editor, "highlighter"):
                sugerencias.update(editor.highlighter.variables_declaradas)
                sugerencias.update(editor.highlighter.clases_declaradas)
                sugerencias.update(editor.highlighter.funciones_declaradas)

            ext_archivo = os.path.splitext(getattr(editor, "ruta_archivo", ""))[1].lower()
            sugerencias.update(self.obtener_comandos_de_extensiones(ext_archivo))
            filtradas = [
                sugerencia for sugerencia in sugerencias
                if sugerencia.lower().startswith(prefijo.lower())
                and sugerencia.lower() != prefijo.lower()
            ]

            if not filtradas:
                completer.popup().hide()
                return

            model = QStringListModel(sorted(filtradas), completer)
            completer.setModel(model)
            completer.setCompletionPrefix(prefijo)
            rect = editor.cursorRect()
            rect.setWidth(
                completer.popup().sizeHintForColumn(0)
                + completer.popup().verticalScrollBar().sizeHint().width()
                + 30
            )
            completer.complete(rect)
            primer_indice = completer.completionModel().index(0, 0)
            if primer_indice.isValid():
                completer.popup().setCurrentIndex(primer_indice)

        actualizacion_pendiente = False

        def programar_actualizacion_autocompletado():
            nonlocal actualizacion_pendiente
            if actualizacion_pendiente:
                return
            actualizacion_pendiente = True

            def actualizar():
                nonlocal actualizacion_pendiente
                actualizacion_pendiente = False
                actualizar_autocompletado()

            QTimer.singleShot(0, actualizar)

        editor.textChanged.connect(programar_actualizacion_autocompletado)

        def manejar_tecla(event):
            completer = getattr(editor, "completer", None)

            # Si el popup de autocompletado está abierto, enter/tab/escape interactúan con él
            if completer and completer.popup().isVisible():
                if event.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Tab, Qt.Key_Backtab):
                    # Insertar el elemento seleccionado del autocompletado
                    index = completer.popup().currentIndex()
                    if index.isValid():
                        completer.activated.emit(index.data())
                    completer.popup().hide()
                    return
                elif event.key() == Qt.Key_Escape:
                    completer.popup().hide()
                    return

            # Interceptar TAB fuera del autocompletado (4 espacios)
            if event.key() == Qt.Key_Tab:
                editor.insertPlainText("    ")
                return

            # Auto-cerrar comillas, paréntesis y llaves/corchetes
            texto = event.text()
            pares = {'"': '""', "'": "''", '(': '()', '[': '[]', '{': '{}', '<': '<>'}
            if texto in pares:
                editor.insertPlainText(pares[texto])
                editor.moveCursor(QTextCursor.Left)
                return
            elif texto == "/":
                editor.insertPlainText("/")
                return

            # Borrar 4 espacios con Backspace
            elif event.key() == Qt.Key_Backspace:
                cursor = editor.textCursor()
                if not cursor.hasSelection():
                    posicion_en_bloque = cursor.positionInBlock()
                    texto_linea = cursor.block().text()
                    texto_antes_del_cursor = texto_linea[:posicion_en_bloque]
                    if texto_antes_del_cursor.endswith("    "):
                        cursor.movePosition(cursor.MoveOperation.Left, cursor.MoveMode.KeepAnchor, 4)
                        cursor.removeSelectedText()
                        return

            # Duplicar línea con Ctrl + D
            elif event.key() == Qt.Key_D and (event.modifiers() & Qt.ControlModifier):
                cursor = editor.textCursor()
                cursor.select(cursor.SelectionType.LineUnderCursor)
                texto_linea = cursor.selectedText()
                editor.insertPlainText("\n" + texto_linea)
                return

            # Indentación automática con ENTER 
            elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
                cursor = editor.textCursor()
                texto_linea = cursor.block().text()

                espacios_iniciales = len(texto_linea) - len(texto_linea.lstrip(" "))
                indentacion = " " * espacios_iniciales

                linea_limpia = texto_linea.rstrip()
                if linea_limpia.endswith(":") or linea_limpia.endswith(">") or linea_limpia.endswith("(") or linea_limpia.endswith("{"):
                    indentacion += "    "

                editor.insertPlainText("\n" + indentacion)
                return  

            # comportamiento predeterminado 
            evento_tecla_original(event)
        editor.keyPressEvent = manejar_tecla

    def cerrar_pestana(self, index: int):
        # Obtener el editor de la pestaña que se quiere cerrar
        editor = self.editor_de_codigo_tab.widget(index)
        
        # Remover la pestaña del TabWidget
        self.editor_de_codigo_tab.removeTab(index)
        
        # Liberar la memoria del widget
        if editor:
            editor.deleteLater()

    def aplicar_resaltado_sintaxis(self, editor, ruta_archivo):
        ext=os.path.splitext(ruta_archivo)[1].lower() if ruta_archivo else ""
        editor.highlighter=self.ResaltadorCodigo(editor.document(), ext)

    def configurar_autocompletado (self, editor):
        completer = QCompleter(self.window)
        completer.setWidget(editor)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        popup = completer.popup()
        popup.setStyleSheet("""
            QAbstractItemView {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 4px;
                color: #f8fafc;
                outline: 0px;
                padding: 4px;
            }
            QAbstractItemView::item {
                padding: 4px 8px;
                border-radius: 2px;
            }
            QAbstractItemView::item:selected {
                background-color: #334155;
                color: #38bdf8;
            }
        """)
        editor.completer = completer

        def insertar_completado(completion):
            if completer.widget() != editor:
                return
            tc = editor.textCursor()
            prefijo = completer.completionPrefix()
            tc.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefijo))
            tc.insertText(completion)
            editor.setTextCursor(tc)

        completer.activated.connect(insertar_completado)

    def obtener_comandos_de_extensiones(self, extension_archivo):
        db_path = database_path("ISPIDE.db")
        lang = extension_archivo.lower().lstrip(".") if extension_archivo else ""
        if lang in self._comandos_extensiones_cache:
            return set(self._comandos_extensiones_cache[lang])

        comandos_extensiones = set()
        try:
            with sqlite3.connect(db_path) as conexion:
                extensiones = conexion.execute(
                    "SELECT ruta_bd FROM extenciones_bd WHERE activa = 1"
                ).fetchall()

            for (ruta_ext,) in extensiones:
                ruta_ext = database_path(ruta_ext)
                if not os.path.exists(ruta_ext):
                    continue
                try:
                    with sqlite3.connect(ruta_ext) as ext_conn:
                        filas = ext_conn.execute(
                            "SELECT nombre FROM comandos WHERE LOWER(lenguaje) = ? OR LOWER(lenguaje) = 'global'",
                            (lang,)
                        ).fetchall()
                    comandos_extensiones.update(fila[0] for fila in filas)
                except Exception as e:
                    print(f"Error al leer la extensión {ruta_ext}: {e}")
        except Exception as e:
            print(f"Error al consultar la BD principal: {e}")

        self._comandos_extensiones_cache[lang] = frozenset(comandos_extensiones)
        return set(comandos_extensiones)

    def crear_visor_imagen(self, ruta_archivo):
        scroll_area = QScrollArea()
        scroll_area.setStyleSheet("background-color: #0f172a;")
        scroll_area.setAlignment(Qt.AlignCenter)
        label_imagen = QLabel()
        pixmap = QPixmap(ruta_archivo)
        if pixmap.isNull():
            QMessageBox.warning(self.window, "Error", "No se pudo cargar la imagen")
            return None
        label_imagen.setPixmap(pixmap)
        scroll_area.setWidget(label_imagen)
        scroll_area.ruta_archivo = ruta_archivo
        return scroll_area

    def crear_visor_sqlite(self, ruta_archivo):
        widget_contenedor = QWidget()
        layout_principal = QVBoxLayout(widget_contenedor)

        tab_submodos = QTabWidget()
        widget_visual = QWidget()
        layout_visual = QVBoxLayout(widget_visual)

        layout_barras = QHBoxLayout()
        combo_tablas = QComboBox()
        combo_tablas.setStyleSheet("""
            QComboBox {
                background-color: #1e293b; color: #f8fafc;
                border: 1px solid #334155; padding: 6px; border-radius: 4px;
            }
        """)

        # Botones de Acción
        btn_nueva_fila = QPushButton("➕ Nueva Fila")
        btn_eliminar_fila = QPushButton("➖ Eliminar Fila")
        btn_nueva_columna = QPushButton("➕ Nueva Columna")
        btn_nueva_tabla = QPushButton("➕ Nueva Tabla")
        btn_guardar_cambios = QPushButton("💾 Guardar Cambios")
        btn_refrescar = QPushButton("🔄 Actualizar")

        # Estilos rápidos para los botones
        estilo_btn_secundario = "QPushButton { background-color: #334155; color: #f8fafc; border-radius: 4px; padding: 6px 12px; } QPushButton:hover { background-color: #475569; }"
        btn_refrescar.setStyleSheet(estilo_btn_secundario)
        btn_nueva_fila.setStyleSheet(estilo_btn_secundario)
        btn_eliminar_fila.setStyleSheet(estilo_btn_secundario)
        btn_nueva_columna.setStyleSheet(estilo_btn_secundario)
        btn_nueva_tabla.setStyleSheet(estilo_btn_secundario)

        btn_guardar_cambios.setStyleSheet("""
            QPushButton {
                background-color: #0284c7; color: #ffffff;
                font-weight: bold; border-radius: 4px; padding: 6px 12px;
            }
            QPushButton:hover { background-color: #0369a1; }
        """)

        layout_barras.addWidget(QLabel("Tabla:"))
        layout_barras.addWidget(combo_tablas, 1)
        layout_barras.addWidget(btn_nueva_fila)
        layout_barras.addWidget(btn_eliminar_fila)
        layout_barras.addWidget(btn_nueva_columna)
        layout_barras.addWidget(btn_nueva_tabla)
        layout_barras.addWidget(btn_refrescar)
        layout_barras.addWidget(btn_guardar_cambios)

        layout_edicion = QHBoxLayout()
        combo_tipo_edicion = QComboBox()
        combo_tipo_edicion.addItems(["Tabla", "Columna", "Fila"])
        combo_objetivo_edicion = QComboBox()
        btn_editar_seleccionado = QPushButton("✏ Editar seleccionado")
        btn_editar_seleccionado.setStyleSheet(estilo_btn_secundario)
        layout_edicion.addWidget(QLabel("Modificar:"))
        layout_edicion.addWidget(combo_tipo_edicion)
        layout_edicion.addWidget(combo_objetivo_edicion, 1)
        layout_edicion.addWidget(btn_editar_seleccionado)

        tabla_datos = QTableWidget()
        tabla_datos.setStyleSheet("""
            QTableWidget {
                background-color: #0f172a; color: #f8fafc;
                gridline-color: #334155;
            }
            QHeaderView::section {
                background-color: #1e293b; color: #38bdf8;
                padding: 4px; border: 1px solid #334155; font-weight: bold;
            }
        """)

        layout_visual.addLayout(layout_barras)
        layout_visual.addLayout(layout_edicion)
        layout_visual.addWidget(tabla_datos)

        # Variables de control
        tabla_actual = {
            "nombre": "", "pk_columnas": [], "columnas": [],
            "info_columnas": [], "rowid_alias": None
        }

        def citar_identificador(nombre):
            return '"' + nombre.replace('"', '""') + '"'

        def construir_filtro_identidad(identidad):
            return " AND ".join(
                (
                    citar_identificador(tabla_actual["rowid_alias"])
                    if nombre == "__ispide_rowid__"
                    else citar_identificador(nombre)
                ) + " IS ?"
                for nombre in identidad
            )

        widget_sql = QWidget()
        layout_sql = QVBoxLayout(widget_sql)

        editor_sql = QPlainTextEdit()
        editor_sql.setPlaceholderText("Escribe tu consulta SQL aquí (ej. SELECT * FROM tabla)...")
        editor_sql.setStyleSheet("background-color: #0f172a; color: #f8fafc; font-family: Consolas; font-size: 13px;")

        # --- Configurar Completer en el Editor SQL ---
        completer_sql = QCompleter(widget_contenedor)
        completer_sql.setWidget(editor_sql)
        completer_sql.setCompletionMode(QCompleter.PopupCompletion)
        completer_sql.setCaseSensitivity(Qt.CaseInsensitive)
        
        popup_sql = completer_sql.popup()
        popup_sql.setStyleSheet("""
            QAbstractItemView {
                background-color: #1e293b; border: 1px solid #334155;
                border-radius: 4px; color: #f8fafc; outline: 0px; padding: 4px;
            }
            QAbstractItemView::item:selected {
                background-color: #334155; color: #38bdf8;
            }
        """)

        def insertar_completado_sql(completion):
            if completer_sql.widget() != editor_sql:
                return
            tc = editor_sql.textCursor()
            prefijo = completer_sql.completionPrefix()
            tc.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefijo))
            tc.insertText(completion)
            editor_sql.setTextCursor(tc)

        completer_sql.activated.connect(insertar_completado_sql)

        def actualizar_sugerencias_sql():
            cursor = editor_sql.textCursor()
            cursor.select(cursor.SelectionType.WordUnderCursor)
            prefijo = cursor.selectedText()
            if not prefijo:
                completer_sql.popup().hide()
                return

            sugerencias = {
                "SELECT", "FROM", "WHERE", "INSERT", "INTO", "UPDATE", "DELETE",
                "CREATE", "TABLE", "DROP", "ALTER", "ADD", "COLUMN", "JOIN",
                "LEFT", "RIGHT", "INNER", "GROUP BY", "ORDER BY", "PRIMARY KEY",
                "FOREIGN KEY", "REFERENCES", "INTEGER", "TEXT", "REAL", "NOT NULL"
            }
            sugerencias.update(obtener_tablas())
            sugerencias.update(tabla_actual.get("columnas", []))
            filtradas = [
                sugerencia for sugerencia in sugerencias
                if sugerencia.lower().startswith(prefijo.lower())
                and sugerencia.lower() != prefijo.lower()
            ]
            if not filtradas:
                completer_sql.popup().hide()
                return

            model = QStringListModel(sorted(filtradas), completer_sql)
            completer_sql.setModel(model)
            completer_sql.setCompletionPrefix(prefijo)
            rect = editor_sql.cursorRect()
            rect.setWidth(completer_sql.popup().sizeHintForColumn(0) + 30)
            completer_sql.complete(rect)
            primer_indice = completer_sql.completionModel().index(0, 0)
            if primer_indice.isValid():
                completer_sql.popup().setCurrentIndex(primer_indice)

        actualizacion_sql_pendiente = False

        def programar_actualizacion_sql():
            nonlocal actualizacion_sql_pendiente
            if actualizacion_sql_pendiente:
                return
            actualizacion_sql_pendiente = True

            def actualizar():
                nonlocal actualizacion_sql_pendiente
                actualizacion_sql_pendiente = False
                actualizar_sugerencias_sql()

            QTimer.singleShot(0, actualizar)

        editor_sql.textChanged.connect(programar_actualizacion_sql)

        # Evento de teclado para aceptar o cerrar sugerencias SQL
        evento_original_sql = editor_sql.keyPressEvent
        def manejar_tecla_sql(event):
            if completer_sql.popup().isVisible():
                if event.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Tab):
                    index = completer_sql.popup().currentIndex()
                    if index.isValid():
                        completer_sql.activated.emit(index.data())
                    completer_sql.popup().hide()
                    return
                elif event.key() == Qt.Key_Escape:
                    completer_sql.popup().hide()
                    return

            evento_original_sql(event)

        editor_sql.keyPressEvent = manejar_tecla_sql

        btn_ejecutar_sql = QPushButton("▶ Ejecutar SQL")
        btn_ejecutar_sql.setStyleSheet("""
            QPushButton {
                background-color: #16a34a; color: #ffffff;
                font-weight: bold; border-radius: 4px; padding: 6px 12px;
            }
            QPushButton:hover { background-color: #15803d; }
        """)

        resultado_sql = QPlainTextEdit()
        resultado_sql.setReadOnly(True)
        resultado_sql.setMaximumHeight(120)
        resultado_sql.setStyleSheet("background-color: #1e293b; color: #38bdf8; font-family: Consolas;")

        layout_sql.addWidget(editor_sql)
        layout_sql.addWidget(btn_ejecutar_sql)
        layout_sql.addWidget(resultado_sql)

        tab_submodos.addTab(widget_visual, "📊 Vista Visual")
        tab_submodos.addTab(widget_sql, "💻 Consulta por Código (SQL)")
        layout_principal.addWidget(tab_submodos)

        def obtener_tablas():
            with sqlite3.connect(ruta_archivo) as conn:
                cur = conn.cursor()
                cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
                return [fila[0] for fila in cur.fetchall()]

        def actualizar_objetivos_edicion():
            tipo = combo_tipo_edicion.currentText()
            combo_objetivo_edicion.clear()
            if tipo == "Tabla":
                combo_objetivo_edicion.addItems(obtener_tablas())
            elif tipo == "Columna":
                combo_objetivo_edicion.addItems(tabla_actual["columnas"])
            else:
                for row in range(tabla_datos.rowCount()):
                    primero = tabla_datos.item(row, 0)
                    valor = primero.text() if primero else ""
                    combo_objetivo_edicion.addItem(f"Fila {row + 1} — {valor}", row)

        def actualizar_lista_tablas(seleccion=None):
            tablas = obtener_tablas()
            combo_tablas.blockSignals(True)
            combo_tablas.clear()
            combo_tablas.addItems(tablas)
            if seleccion in tablas:
                combo_tablas.setCurrentText(seleccion)
            combo_tablas.blockSignals(False)
            actualizar_objetivos_edicion()

        def cargar_datos_tabla(nombre_tabla):
            tabla_datos.blockSignals(True)
            if not nombre_tabla:
                tabla_actual.update({
                    "nombre": "", "pk_columnas": [], "columnas": [],
                    "info_columnas": [], "rowid_alias": None
                })
                tabla_datos.setRowCount(0)
                tabla_datos.setColumnCount(0)
                tabla_datos.blockSignals(False)
                actualizar_objetivos_edicion()
                return

            try:
                with sqlite3.connect(ruta_archivo) as conn:
                    cur = conn.cursor()
                    cur.execute(f"PRAGMA table_info({citar_identificador(nombre_tabla)});")
                    info_columnas = cur.fetchall()
                    columnas = [col[1] for col in info_columnas]
                    pk_columnas = [col[1] for col in sorted(info_columnas, key=lambda col: col[5]) if col[5] > 0]
                    rowid_alias = next(
                        (
                            alias for alias in ("_rowid_", "rowid", "oid")
                            if alias.lower() not in {col.lower() for col in columnas}
                        ),
                        None
                    )

                    if rowid_alias:
                        try:
                            cur.execute(
                                f"SELECT {rowid_alias} AS __ispide_internal_rowid__, * "
                                f"FROM {citar_identificador(nombre_tabla)} LIMIT 500;"
                            )
                            incluye_rowid = True
                        except sqlite3.OperationalError:
                            if not pk_columnas:
                                raise
                            cur.execute(f"SELECT * FROM {citar_identificador(nombre_tabla)} LIMIT 500;")
                            incluye_rowid = False
                    else:
                        cur.execute(f"SELECT * FROM {citar_identificador(nombre_tabla)} LIMIT 500;")
                        incluye_rowid = False
                    filas = cur.fetchall()

                tabla_actual.update({
                    "nombre": nombre_tabla,
                    "pk_columnas": pk_columnas,
                    "columnas": columnas,
                    "info_columnas": info_columnas,
                    "rowid_alias": rowid_alias if incluye_rowid else None
                })
                tabla_datos.setRowCount(len(filas))
                tabla_datos.setColumnCount(len(columnas))
                tabla_datos.setHorizontalHeaderLabels(columnas)

                for row, fila in enumerate(filas):
                    valores = fila[1:] if incluye_rowid else fila
                    identidad = (
                        {"__ispide_rowid__": fila[0]} if incluye_rowid
                        else {col: valores[columnas.index(col)] for col in pk_columnas}
                    )
                    valores_originales = dict(zip(columnas, valores))
                    for col_index, valor in enumerate(valores):
                        item = QTableWidgetItem("" if valor is None else str(valor))
                        if col_index == 0:
                            item.setData(Qt.UserRole, {
                                "values": valores_originales,
                                "identity": identidad
                            })
                        tabla_datos.setItem(row, col_index, item)

                tabla_datos.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo cargar la tabla: {e}")
            finally:
                tabla_datos.blockSignals(False)
                actualizar_objetivos_edicion()

        # --- Crear tablas, columnas y filas ---
        def crear_tabla_visual():
            nombre, aceptado = QInputDialog.getText(self.window, "Nueva tabla", "Nombre de la tabla:")
            nombre = nombre.strip()
            if not aceptado or not nombre:
                return
            try:
                with sqlite3.connect(ruta_archivo) as conn:
                    conn.execute(
                        f"CREATE TABLE {citar_identificador(nombre)} "
                        '(id INTEGER PRIMARY KEY AUTOINCREMENT);'
                    )
                actualizar_lista_tablas(nombre)
                cargar_datos_tabla(nombre)
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo crear la tabla: {e}")

        def agregar_columna_visual():
            nombre_tabla = tabla_actual["nombre"]
            if not nombre_tabla:
                QMessageBox.information(self.window, "Info", "Selecciona una tabla primero.")
                return

            dialogo = QDialog(self.window)
            dialogo.setWindowTitle(f"Nueva columna — {nombre_tabla}")
            dialogo.setStyleSheet("background-color: #1e293b; color: #f8fafc;")
            formulario = QFormLayout(dialogo)
            txt_nombre = QLineEdit()
            combo_tipo = QComboBox()
            combo_tipo.addItems(["INTEGER", "TEXT", "REAL", "BLOB", "NUMERIC"])
            txt_default = QLineEdit()
            txt_default.setPlaceholderText("Valor predeterminado (opcional)")
            chk_not_null = QCheckBox("NOT NULL")
            formulario.addRow("Nombre:", txt_nombre)
            formulario.addRow("Tipo:", combo_tipo)
            formulario.addRow("Default:", txt_default)
            formulario.addRow(chk_not_null)
            btn_crear = QPushButton("Añadir columna")
            formulario.addRow(btn_crear)

            def aplicar_nueva_columna():
                col_name = txt_nombre.text().strip()
                if not col_name:
                    QMessageBox.warning(dialogo, "Dato requerido", "Escribe un nombre para la columna.")
                    return
                definicion = f"{citar_identificador(col_name)} {combo_tipo.currentText()}"
                default = txt_default.text()
                if default:
                    definicion += " DEFAULT '" + default.replace("'", "''") + "'"
                if chk_not_null.isChecked():
                    definicion += " NOT NULL"
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(
                            f"ALTER TABLE {citar_identificador(nombre_tabla)} ADD COLUMN {definicion};"
                        )
                    dialogo.accept()
                    cargar_datos_tabla(nombre_tabla)
                except Exception as e:
                    QMessageBox.warning(dialogo, "Error", f"No se pudo añadir la columna: {e}")

            btn_crear.clicked.connect(aplicar_nueva_columna)
            dialogo.exec()

        def agregar_fila_visual():
            if not tabla_actual["nombre"]:
                QMessageBox.information(self.window, "Info", "Selecciona una tabla primero.")
                return
            row = tabla_datos.rowCount()
            tabla_datos.insertRow(row)
            for col in range(tabla_datos.columnCount()):
                tabla_datos.setItem(row, col, QTableWidgetItem(""))
            actualizar_objetivos_edicion()

        def eliminar_fila_visual():
            row = tabla_datos.currentRow()
            if row < 0:
                QMessageBox.information(self.window, "Info", "Selecciona una fila para eliminar.")
                return
            primero = tabla_datos.item(row, 0)
            metadata = primero.data(Qt.UserRole) if primero else None
            if not metadata:
                tabla_datos.removeRow(row)
                actualizar_objetivos_edicion()
                return
            if QMessageBox.question(
                self.window, "Eliminar", "¿Deseas eliminar este registro de la base de datos?"
            ) != QMessageBox.Yes:
                return
            try:
                identidad = metadata["identity"]
                where = construir_filtro_identidad(identidad)
                with sqlite3.connect(ruta_archivo) as conn:
                    conn.execute(
                        f"DELETE FROM {citar_identificador(tabla_actual['nombre'])} "
                        f"WHERE {where};",
                        tuple(identidad.values())
                    )
                tabla_datos.removeRow(row)
                actualizar_objetivos_edicion()
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"No se pudo eliminar la fila: {e}")

        def editar_tabla_visual(nombre_tabla):
            dialogo = QDialog(self.window)
            dialogo.setWindowTitle(f"Editar tabla — {nombre_tabla}")
            dialogo.setStyleSheet("background-color: #1e293b; color: #f8fafc;")
            formulario = QFormLayout(dialogo)
            txt_nombre = QLineEdit(nombre_tabla)
            formulario.addRow("Nombre:", txt_nombre)
            btn_renombrar = QPushButton("Guardar nombre")
            btn_eliminar = QPushButton("Eliminar tabla")
            formulario.addRow(btn_renombrar, btn_eliminar)

            def renombrar():
                nuevo_nombre = txt_nombre.text().strip()
                if not nuevo_nombre:
                    QMessageBox.warning(dialogo, "Dato requerido", "El nombre no puede estar vacío.")
                    return
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(
                            f"ALTER TABLE {citar_identificador(nombre_tabla)} "
                            f"RENAME TO {citar_identificador(nuevo_nombre)};"
                        )
                    dialogo.accept()
                    actualizar_lista_tablas(nuevo_nombre)
                    cargar_datos_tabla(nuevo_nombre)
                except Exception as e:
                    QMessageBox.warning(dialogo, "Error", f"No se pudo renombrar la tabla: {e}")

            def eliminar():
                if QMessageBox.question(
                    dialogo, "Eliminar tabla",
                    f"¿Eliminar la tabla «{nombre_tabla}» y todos sus registros?"
                ) != QMessageBox.Yes:
                    return
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(f"DROP TABLE {citar_identificador(nombre_tabla)};")
                    dialogo.accept()
                    actualizar_lista_tablas()
                    cargar_datos_tabla(combo_tablas.currentText())
                except Exception as e:
                    QMessageBox.warning(dialogo, "Error", f"No se pudo eliminar la tabla: {e}")

            btn_renombrar.clicked.connect(renombrar)
            btn_eliminar.clicked.connect(eliminar)
            dialogo.exec()

        def editar_columna_visual(nombre_columna):
            nombre_tabla = tabla_actual["nombre"]
            dialogo = QDialog(self.window)
            dialogo.setWindowTitle(f"Editar columna — {nombre_columna}")
            dialogo.setStyleSheet("background-color: #1e293b; color: #f8fafc;")
            formulario = QFormLayout(dialogo)
            txt_nombre = QLineEdit(nombre_columna)
            formulario.addRow("Nombre:", txt_nombre)
            btn_renombrar = QPushButton("Guardar nombre")
            btn_eliminar = QPushButton("Eliminar columna")
            formulario.addRow(btn_renombrar, btn_eliminar)

            def renombrar():
                nuevo_nombre = txt_nombre.text().strip()
                if not nuevo_nombre:
                    QMessageBox.warning(dialogo, "Dato requerido", "El nombre no puede estar vacío.")
                    return
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(
                            f"ALTER TABLE {citar_identificador(nombre_tabla)} "
                            f"RENAME COLUMN {citar_identificador(nombre_columna)} "
                            f"TO {citar_identificador(nuevo_nombre)};"
                        )
                    dialogo.accept()
                    cargar_datos_tabla(nombre_tabla)
                except Exception as e:
                    QMessageBox.warning(dialogo, "Error", f"No se pudo renombrar la columna: {e}")

            def eliminar():
                if QMessageBox.question(
                    dialogo, "Eliminar columna",
                    f"¿Eliminar «{nombre_columna}» y sus valores de todos los registros?"
                ) != QMessageBox.Yes:
                    return
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(
                            f"ALTER TABLE {citar_identificador(nombre_tabla)} "
                            f"DROP COLUMN {citar_identificador(nombre_columna)};"
                        )
                    dialogo.accept()
                    cargar_datos_tabla(nombre_tabla)
                except Exception as e:
                    QMessageBox.warning(
                        dialogo, "Error",
                        f"No se pudo eliminar la columna (puede pertenecer a una clave o índice): {e}"
                    )

            btn_renombrar.clicked.connect(renombrar)
            btn_eliminar.clicked.connect(eliminar)
            dialogo.exec()

        def editar_fila_visual(row):
            if row < 0 or row >= tabla_datos.rowCount():
                return
            formulario_dialogo = QDialog(self.window)
            formulario_dialogo.setWindowTitle(f"Editar fila {row + 1}")
            formulario_dialogo.setStyleSheet("background-color: #1e293b; color: #f8fafc;")
            formulario = QFormLayout(formulario_dialogo)
            editores = []
            for col, nombre in enumerate(tabla_actual["columnas"]):
                campo = QLineEdit(tabla_datos.item(row, col).text() if tabla_datos.item(row, col) else "")
                formulario.addRow(nombre + ":", campo)
                editores.append(campo)
            btn_guardar = QPushButton("Guardar fila")
            formulario.addRow(btn_guardar)

            def guardar_fila():
                valores = [campo.text() for campo in editores]
                primero = tabla_datos.item(row, 0)
                metadata = primero.data(Qt.UserRole) if primero else None
                if not metadata:
                    for col, valor in enumerate(valores):
                        tabla_datos.item(row, col).setText(valor)
                    formulario_dialogo.accept()
                    return
                cambios = [
                    (nombre, valores[index])
                    for index, nombre in enumerate(tabla_actual["columnas"])
                    if valores[index] != str(metadata["values"].get(nombre) or "")
                ]
                if not cambios:
                    formulario_dialogo.accept()
                    return
                asignaciones = ", ".join(
                    f"{citar_identificador(nombre)} = ?" for nombre, _ in cambios
                )
                identidad = metadata["identity"]
                where = construir_filtro_identidad(identidad)
                try:
                    with sqlite3.connect(ruta_archivo) as conn:
                        conn.execute(
                            f"UPDATE {citar_identificador(tabla_actual['nombre'])} "
                            f"SET {asignaciones} WHERE {where};",
                            tuple(valor for _, valor in cambios) + tuple(identidad.values())
                        )
                    formulario_dialogo.accept()
                    cargar_datos_tabla(tabla_actual["nombre"])
                except Exception as e:
                    QMessageBox.warning(formulario_dialogo, "Error", f"No se pudo editar la fila: {e}")

            btn_guardar.clicked.connect(guardar_fila)
            formulario_dialogo.exec()

        def editar_seleccionado():
            tipo = combo_tipo_edicion.currentText()
            objetivo = combo_objetivo_edicion.currentText()
            if not objetivo:
                QMessageBox.information(self.window, "Info", "Selecciona un elemento para modificar.")
                return
            if tipo == "Tabla":
                editar_tabla_visual(objetivo)
            elif tipo == "Columna":
                editar_columna_visual(objetivo)
            else:
                editar_fila_visual(combo_objetivo_edicion.currentData())

        def guardar_cambios_visuales():
            nombre_tabla = tabla_actual["nombre"]
            columnas = tabla_actual["columnas"]
            if not nombre_tabla:
                return

            cambios = 0
            try:
                with sqlite3.connect(ruta_archivo) as conn:
                    cur = conn.cursor()
                    for row in range(tabla_datos.rowCount()):
                        valores = [
                            tabla_datos.item(row, col).text() if tabla_datos.item(row, col) else ""
                            for col in range(len(columnas))
                        ]
                        primero = tabla_datos.item(row, 0)
                        metadata = primero.data(Qt.UserRole) if primero else None
                        if not metadata:
                            # Omitir campos vacíos permite que SQLite aplique DEFAULT y AUTOINCREMENT.
                            presentes = [
                                (nombre, valor) for nombre, valor in zip(columnas, valores)
                                if valor != ""
                            ]
                            if presentes:
                                nombres = ", ".join(citar_identificador(nombre) for nombre, _ in presentes)
                                placeholders = ", ".join("?" for _ in presentes)
                                cur.execute(
                                    f"INSERT INTO {citar_identificador(nombre_tabla)} "
                                    f"({nombres}) VALUES ({placeholders});",
                                    tuple(valor for _, valor in presentes)
                                )
                            else:
                                cur.execute(
                                    f"INSERT INTO {citar_identificador(nombre_tabla)} DEFAULT VALUES;"
                                )
                            cambios += 1
                            continue

                        originales = metadata["values"]
                        modificados = [
                            (nombre, valores[index])
                            for index, nombre in enumerate(columnas)
                            if valores[index] != ("" if originales.get(nombre) is None else str(originales.get(nombre)))
                        ]
                        if modificados:
                            asignaciones = ", ".join(
                                f"{citar_identificador(nombre)} = ?" for nombre, _ in modificados
                            )
                            identidad = metadata["identity"]
                            where = construir_filtro_identidad(identidad)
                            cur.execute(
                                f"UPDATE {citar_identificador(nombre_tabla)} "
                                f"SET {asignaciones} WHERE {where};",
                                tuple(valor for _, valor in modificados) + tuple(identidad.values())
                            )
                            cambios += cur.rowcount

                QMessageBox.information(self.window, "Éxito", f"Se guardaron {cambios} cambios.")
                cargar_datos_tabla(nombre_tabla)
            except Exception as e:
                QMessageBox.warning(self.window, "Error", f"Error al guardar: {e}")

        def ejecutar_codigo_sql():
            sentencia = editor_sql.toPlainText().strip()
            if not sentencia:
                return

            try:
                with sqlite3.connect(ruta_archivo) as conn:
                    cur = conn.cursor()
                    cur.execute(sentencia)

                    if sentencia.lower().startswith("select"):
                        filas = cur.fetchall()
                        resultado_sql.setPlainText(f"Filas devueltas ({len(filas)}):\n" + str(filas))
                    else:
                        resultado_sql.setPlainText(
                            f"Sentencia ejecutada con éxito. Filas afectadas: {cur.rowcount}"
                        )

                tabla_seleccionada = combo_tablas.currentText()
                actualizar_lista_tablas(tabla_seleccionada)
                cargar_datos_tabla(combo_tablas.currentText())

            except Exception as e:
                resultado_sql.setPlainText(f"❌ Error SQL: {e}")

        # Inicialización
        tablas_iniciales = obtener_tablas()
        if tablas_iniciales:
            combo_tablas.addItems(tablas_iniciales)
            cargar_datos_tabla(tablas_iniciales[0])

        # Conexiones
        combo_tablas.currentTextChanged.connect(cargar_datos_tabla)
        combo_tablas.currentTextChanged.connect(lambda _nombre: actualizar_objetivos_edicion())
        combo_tipo_edicion.currentTextChanged.connect(lambda _tipo: actualizar_objetivos_edicion())
        btn_refrescar.clicked.connect(lambda: cargar_datos_tabla(combo_tablas.currentText()))
        btn_nueva_fila.clicked.connect(agregar_fila_visual)
        btn_eliminar_fila.clicked.connect(eliminar_fila_visual)
        btn_nueva_columna.clicked.connect(agregar_columna_visual)
        btn_nueva_tabla.clicked.connect(crear_tabla_visual)
        btn_editar_seleccionado.clicked.connect(editar_seleccionado)
        btn_guardar_cambios.clicked.connect(guardar_cambios_visuales)
        btn_ejecutar_sql.clicked.connect(ejecutar_codigo_sql)

        widget_contenedor.ruta_archivo = ruta_archivo
        return widget_contenedor

    class ResaltadorCodigo(QSyntaxHighlighter):
        def __init__(self, document, extencion):
            super().__init__(document)
            self.extension=extencion
            self.rules=[]
            self.variables_declaradas = set()
            self.clases_declaradas = set()
            self.funciones_declaradas = set()
            self.parametros_declarados = set()
            self._patrones_nombres_cache = {}
            self.patron_inicio_importacion = QRegularExpression(
                r'^\s*(?:import\b|from\b.*\bimport\b)'
            )
            self.patron_comentario_python = QRegularExpression(r'#[^\n]*')
            self.patron_identificador_python = QRegularExpression(r'[a-zA-Z_][a-zA-Z0-9_]*')
            self.patron_nombre_parametro_js = QRegularExpression(
                r'^\s*([A-Za-z_$][A-Za-z0-9_$]*)'
            )

            fmt_palabra_clave = QTextCharFormat()
            fmt_palabra_clave.setForeground(QColor("#38bdf8"))
            fmt_palabra_clave.setFontWeight(QFont.Bold)
            
            fmt_cadena = QTextCharFormat()
            fmt_cadena.setForeground(QColor("#4ade80"))

            fmt_comentario = QTextCharFormat()
            fmt_comentario.setForeground(QColor("#64748b"))
            fmt_comentario.setFontItalic(True)
            self.fmt_comentario = fmt_comentario

            fmt_numero = QTextCharFormat()
            fmt_numero.setForeground(QColor("#c084fc"))

            fmt_etiqueta_html = QTextCharFormat()
            fmt_etiqueta_html.setForeground(QColor("#f97316"))

            fmt_atributo_html = QTextCharFormat() 
            fmt_atributo_html.setForeground(QColor("#38bdf8")) 

            fmt_selector_css = QTextCharFormat()
            fmt_selector_css.setForeground(QColor("#a855f7"))

            fmt_funciones = QTextCharFormat()
            fmt_funciones.setForeground(QColor("#60a5fa"))
            self.fmt_funciones = fmt_funciones

            fmt_atributos_python = QTextCharFormat()
            fmt_atributos_python.setForeground(QColor("#f9a8d4"))

            fmt_atributos_js = QTextCharFormat()
            fmt_atributos_js.setForeground(QColor("#f9a8d4"))

            fmt_objetos_js = QTextCharFormat()
            fmt_objetos_js.setForeground(QColor("#38bdf8"))

            self.fmt_parametro = QTextCharFormat()
            self.fmt_parametro.setForeground(QColor("#fb923c"))

            self.fmt_importaciones = QTextCharFormat()
            self.fmt_importaciones.setForeground(QColor("#2dd4bf"))

            self.fmt_variables = QTextCharFormat()
            self.fmt_variables.setForeground(QColor("#a3e635"))

            self.fmt_clase = QTextCharFormat()
            self.fmt_clase.setForeground(QColor("#facc15"))  # Amarillo
            self.fmt_clase.setFontWeight(QFont.Bold)

            fmt_operadores = QTextCharFormat()
            fmt_operadores.setForeground(QColor("#FF9D00"))  # Gris claro

            fmt_decoradores = QTextCharFormat()
            fmt_decoradores.setForeground(QColor("#f472b6"))  # Rosa/Pink

            fmt_delimitadores = QTextCharFormat()
            fmt_delimitadores.setForeground(QColor("#ff00d0"))  # Blanco / Slate muy claro

            self.patrones_declaracion = []
            self.patrones_parametros = []
            self.patrones_importaciones = []

            #operadores
            self.rules.append((QRegularExpression(r'[\+\-\*/%=&\|\^~<>!]+'), fmt_operadores))
            #delimitadores
            self.rules.append((QRegularExpression(r'[\(\)\{\}[\]]'), fmt_delimitadores))
            #numeros
            self.rules.append((QRegularExpression(r'\b\d+\b'), fmt_numero))
            #cadena
            self.rule_cadena = (
                QRegularExpression(r'"[^"\\]*(\\.[^"\\]*)*"|\'[^\'\\]*(\\.[^\'\\]*)*\'|`[^`\\]*(\\.[^`\\]*)*`'), 
                fmt_cadena
            )

            if extencion in [".py"]:
                #Decoradores (@algorandomxd)
                self.rules.append((QRegularExpression(r'@[a-zA-Z_][a-zA-Z0-9_]*'), fmt_decoradores))
                #clases
                self.rules.append((QRegularExpression(r'\bclass\s+([a-zA-Z_][a-zA-Z0-9_]*)'), self.fmt_clase, 1))
                #variables
                self.patrones_declaracion.append(QRegularExpression(
                    r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=(?!=)|//=|\*\*=|[+\-*/%&|^]=|>>=|<<=)'
                ))
                self.patron_asignacion_multiple = QRegularExpression(
                    r'\b((?:[a-zA-Z_][a-zA-Z0-9_]*\s*,\s*)+[a-zA-Z_][a-zA-Z0-9_]*)\s*=(?!=)'
                )
                self.patron_destinos_for = QRegularExpression(
                    r'\b(?:async\s+)?for\s+(.+?)\s+\bin\b'
                )
                self.patrones_declaracion.append(QRegularExpression(
                    r'\b(?:async\s+)?with\b\s+.*?\s+\bas\s+([a-zA-Z_][a-zA-Z0-9_]*)'
                ))
                self.patrones_declaracion.append(QRegularExpression(
                    r'\bexcept\b.*?\bas\s+([a-zA-Z_][a-zA-Z0-9_]*)'
                ))
                self.patron_anotacion = QRegularExpression(
                    r'^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*[^=]*(?:=(?!=).*)?$'
                )
                self.patrones_declaracion.append(self.patron_anotacion)
                self.patron_funcion_declarada_python = QRegularExpression(
                    r'\b(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\('
                )
                self.rules.append((QRegularExpression(r'(?<=\.)[a-zA-Z_][a-zA-Z0-9_]*\b'), fmt_atributos_python))
                #funciones
                self.rules.append((QRegularExpression(
                    r'\b[a-zA-Z_][a-zA-Z0-9_]*(?=\s*\()'
                ), fmt_funciones))
                #parametros
                self.patron_parametro_regex = QRegularExpression(
                    r'(?<=\()[a-zA-Z_][a-zA-Z0-9_]*(?=\s*(?:,|\)))'
                    r'|(?<=,\s)[a-zA-Z_][a-zA-Z0-9_]*(?=\s*(?:,|\)))'
                )
                self.rules.append((self.patron_parametro_regex, self.fmt_parametro))
                self.patrones_parametros.append(self.patron_parametro_regex)
                #importaciones
                self.patron_import_regex = QRegularExpression(r'\b[A-Za-z_][A-Za-z0-9_]*\b')
                self.rules.append((self.patron_import_regex, self.fmt_importaciones))
                self.patrones_importaciones.append(QRegularExpression(
                    r'\b(?:from\s+[A-Za-z_][A-Za-z0-9_.]*\s+import|import)\s*\(?\s*'
                    r'([A-Za-z_][A-Za-z0-9_]*(?:\s+as\s+[A-Za-z_][A-Za-z0-9_]*)?'
                    r'(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*(?:\s+as\s+[A-Za-z_][A-Za-z0-9_]*)?)*)'
                ))
                #especiales
                keywords = ["def", "continue", "global", "raise", "Exception","not", "and", "is", "or", "finally", "class", "import", "from", "return", "if", "elif", "else", "while", "for", "in", "try", "except", "with", "as", "pass", "lambda", "True", "False", "None", "self", "int", "str"]
                for kw in keywords:
                    self.rules.append((QRegularExpression(r'\b'+kw+r'\b'), fmt_palabra_clave))
                #comentario
                self.rules.append((QRegularExpression(r'#[^\n]*'), fmt_comentario))

            elif extencion in [".js", ".ts"]:
                self.patron_exclusion_declaraciones_js = QRegularExpression(
                    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/'
                )
                #decoradores
                self.rules.append((QRegularExpression(r'@[a-zA-Z_][a-zA-Z0-9_]*'), fmt_decoradores))
                #clases
                self.rules.append((QRegularExpression(r'\bclass\s+([a-zA-Z_][a-zA-Z0-9_]*)'), self.fmt_clase, 1))
                #variables
                self.patrones_declaracion.append(QRegularExpression(
                    r'\b(?:let|const|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)'
                ))
                self.patron_parametros_funcion_js = QRegularExpression(
                    r'\bfunction(?:\s+[A-Za-z_$][A-Za-z0-9_$]*)?\s*\(([^()]*)\)'
                )
                self.patron_parametros_flecha_js = QRegularExpression(r'\(([^()]*)\)\s*=>')
                self.patron_parametro_flecha_simple_js = QRegularExpression(
                    r'\b([A-Za-z_$][A-Za-z0-9_$]*)\s*=>'
                )
                self.patron_funcion_declarada_js = QRegularExpression(
                    r'\bfunction\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\('
                )
                self.patron_funcion_flecha_js = QRegularExpression(
                    r'\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*'
                    r'(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][A-Za-z0-9_$]*\s*=>)'
                )
                self.rules.append((QRegularExpression(r'(?<=\.)[A-Za-z_$][A-Za-z0-9_$]*\b'), fmt_atributos_js))
                self.rules.append((QRegularExpression(r'\b[A-Za-z_$][A-Za-z0-9_$]*(?=\s*:)'), fmt_atributos_js))
                self.rules.append((QRegularExpression(
                    r'\b[A-Za-z_$][A-Za-z0-9_$]*(?=\s*\()'
                ), fmt_funciones))
                self.rules.append((QRegularExpression(
                    r'\b(?:document|window|console|JSON|Math|Number|Array|URLSearchParams|Promise|Error)\b'
                ), fmt_objetos_js))
                #funciones
                #parametros
                self.patron_parametro_regex = QRegularExpression(
                    r'(?<=\()[a-zA-Z_][a-zA-Z0-9_]*(?=\s*(?:,|\)))'
                    r'|(?<=,\s)[a-zA-Z_][a-zA-Z0-9_]*(?=\s*(?:,|\)))'
                )
                self.rules.append((self.patron_parametro_regex, self.fmt_parametro))
                self.patrones_parametros.append(self.patron_parametro_regex)
                # Etiquetas HTML <tag> o </tag>
                self.rules.append((QRegularExpression(r'</?[a-zA-Z0-9]+>?'), fmt_etiqueta_html))
                # Atributos dentro de etiquetas (class=, href=)
                self.rules.append((QRegularExpression(r'\b[a-zA-Z\-]+(?=\=)'), fmt_atributo_html))
                
                #especiales
                keywords = ["function", "var", "let", "const", "return", "if", "else", "for", "while", "switch", "case", "break", "continue", "new", "this", "import", "export", "default", "class", "extends", "super", "try", "catch", "finally", "throw", "typeof", "instanceof", "in", "of", "true", "false", "null", "undefined", "async", "await", "void", "delete"]
                for kw in keywords:
                    self.rules.append((QRegularExpression(r'\b' + kw + r'\b'), fmt_palabra_clave))

                #comentario
                self.rules.append((QRegularExpression(r'//[^\n]*'), fmt_comentario))
                self.rules.append((QRegularExpression(r'<!--[^\n]*-->'), fmt_comentario))
                
            elif extencion in [".html", ".htm"]:
                # Etiquetas HTML <tag> o </tag>
                self.rules.append((QRegularExpression(r'</?[a-zA-Z0-9]+>?'), fmt_etiqueta_html))
                # Atributos dentro de etiquetas (class=, href=)
                self.rules.append((QRegularExpression(r'\b[a-zA-Z\-]+(?=\=)'), fmt_atributo_html))
                self.rules.append((QRegularExpression(r'<!--[^\n]*-->'), fmt_comentario))
            elif extencion in [".css"]:
                # Selectores (.clase, #id, tag)
                self.rules.append((QRegularExpression(r'[\.\#]?[a-zA-Z0-9_\-]+(?=\s*\{)'), fmt_selector_css))
                # Propiedades CSS (color:, margin:)
                self.rules.append((QRegularExpression(r'\b[a-zA-Z\-]+(?=\s*:)'), fmt_palabra_clave))
                self.rules.append((QRegularExpression(r'/\*.*?\*/'), fmt_comentario))
            elif extencion in [".sql"]:
                keywords = ["SELECT", "FROM", "WHERE", "INSERT", "INTO", "UPDATE", "DELETE", "CREATE", "TABLE", "DROP", "ALTER", "JOIN", "ON", "GROUP", "BY", "ORDER", "HAVING", "LIMIT", "PRIMARY", "KEY", "NOT", "NULL"
                ]
                for kw in keywords:
                    pattern = QRegularExpression(r'\b' + kw + r'\b', QRegularExpression.PatternOption.CaseInsensitiveOption)
                    self.rules.append((pattern, fmt_palabra_clave))
                    self.rules.append((QRegularExpression(r'--[^\n]*'), fmt_comentario))

            
            # Y también la agregamos a las reglas generales
            self.rules.append(self.rule_cadena)

        def _regiones_template_javascript(self, text, estado_previo):
            dentro_template = estado_previo == -4
            profundidad_interpolacion = estado_previo - 100 if estado_previo >= 100 else 0
            if not dentro_template and not profundidad_interpolacion and "`" not in text:
                return [], 0

            regiones = []
            inicio_template = 0 if dentro_template else None
            posicion = 0

            def saltar_cadena(indice, comilla):
                indice += 1
                while indice < len(text):
                    if text[indice] == "\\":
                        indice += 2
                    elif text[indice] == comilla:
                        return indice + 1
                    else:
                        indice += 1
                return len(text)

            def cerrar_interpolacion(indice, profundidad):
                while indice < len(text):
                    caracter = text[indice]
                    if caracter in ("'", '"'):
                        indice = saltar_cadena(indice, caracter)
                    elif text.startswith("//", indice):
                        return None, profundidad
                    elif text.startswith("/*", indice):
                        cierre_comentario = text.find("*/", indice + 2)
                        if cierre_comentario < 0:
                            return None, profundidad
                        indice = cierre_comentario + 2
                    elif caracter == "{":
                        profundidad += 1
                        indice += 1
                    elif caracter == "}":
                        profundidad -= 1
                        if profundidad == 0:
                            return indice, 0
                        indice += 1
                    else:
                        indice += 1
                return None, profundidad

            while posicion < len(text):
                if profundidad_interpolacion:
                    cierre, profundidad_interpolacion = cerrar_interpolacion(
                        posicion, profundidad_interpolacion
                    )
                    if cierre is None:
                        return regiones, 100 + profundidad_interpolacion
                    regiones.append((cierre, cierre + 1))
                    posicion = cierre + 1
                    dentro_template = True
                    inicio_template = posicion
                    continue

                if dentro_template:
                    cursor = posicion
                    evento = None
                    while cursor < len(text):
                        if text[cursor] == "\\":
                            cursor += 2
                        elif text.startswith("${", cursor):
                            evento = (cursor, "interpolacion")
                            break
                        elif text[cursor] == "`":
                            evento = (cursor, "cierre")
                            break
                        else:
                            cursor += 1

                    if evento is None:
                        regiones.append((inicio_template, len(text)))
                        return regiones, -4
                    posicion_evento, tipo_evento = evento
                    if tipo_evento == "interpolacion":
                        regiones.append((inicio_template, posicion_evento + 2))
                        posicion = posicion_evento + 2
                        profundidad_interpolacion = 1
                    else:
                        regiones.append((inicio_template, posicion_evento + 1))
                        posicion = posicion_evento + 1
                        dentro_template = False
                        inicio_template = None
                    continue

                cursor = posicion
                while cursor < len(text):
                    if text.startswith("//", cursor):
                        cursor = len(text)
                    elif text.startswith("/*", cursor):
                        cierre_comentario = text.find("*/", cursor + 2)
                        cursor = len(text) if cierre_comentario < 0 else cierre_comentario + 2
                    elif text[cursor] in ("'", '"'):
                        cursor = saltar_cadena(cursor, text[cursor])
                    elif text[cursor] == "\\":
                        cursor += 2
                    elif text[cursor] == "`":
                        dentro_template = True
                        inicio_template = cursor
                        posicion = cursor + 1
                        break
                    else:
                        cursor += 1
                else:
                    return regiones, 0

            if dentro_template:
                regiones.append((inicio_template, len(text)))
                return regiones, -4
            return regiones, 0

        def _patron_nombres(self, clave, nombres):
            if not nombres:
                return None
            cantidad = len(nombres)
            cache = self._patrones_nombres_cache.get(clave)
            if cache is None or cache[0] != cantidad:
                patron = r'\b(' + '|'.join(
                    map(QRegularExpression.escape, nombres)
                ) + r')\b'
                cache = (cantidad, QRegularExpression(patron))
                self._patrones_nombres_cache[clave] = cache
            return cache[1]

        def highlightBlock(self, text):             
            estado_previo = self.previousBlockState()
            inicia_importacion = (
                self.extension == ".py"
                and self.patron_inicio_importacion.match(text).hasMatch()
            )

            profundidad_importacion = (
                estado_previo if estado_previo > 0 else 0
            )
            if inicia_importacion:
                profundidad_importacion = 0

            es_importacion = self.extension == ".py" and (inicia_importacion or profundidad_importacion > 0)

            if es_importacion:
                profundidad_importacion += text.count("(") - text.count(")")

            regiones_cadenas_triples = []
            estado_cadena_triple = 0
            if self.extension == ".py":
                delimitador = { -2: '"""', -3: "'''" }.get(estado_previo)
                inicio_cadena_triple = 0 if delimitador else None
                if delimitador:
                    estado_cadena_triple = estado_previo
                posicion = 0
                while posicion < len(text):
                    if delimitador:
                        inicio = inicio_cadena_triple if inicio_cadena_triple is not None else posicion
                        cierre = text.find(delimitador, posicion)
                        while cierre >= 0:
                            barras = 0
                            indice = cierre - 1
                            while indice >= 0 and text[indice] == "\\":
                                barras += 1
                                indice -= 1
                            if barras % 2 == 0:
                                break
                            cierre = text.find(delimitador, cierre + 3)
                        if cierre < 0:
                            regiones_cadenas_triples.append((inicio, len(text)))
                            break
                        regiones_cadenas_triples.append((inicio, cierre + 3))
                        posicion = cierre + 3
                        delimitador = None
                        inicio_cadena_triple = None
                        estado_cadena_triple = 0
                        continue

                    candidatos = [
                        (text.find('"""', posicion), '"""', -2),
                        (text.find("'''", posicion), "'''", -3),
                    ]
                    candidatos = [candidato for candidato in candidatos if candidato[0] >= 0]
                    if not candidatos:
                        break
                    inicio, nuevo_delimitador, nuevo_estado = min(candidatos, key=lambda candidato: candidato[0])
                    barras = 0
                    indice = inicio - 1
                    while indice >= 0 and text[indice] == "\\":
                        barras += 1
                        indice -= 1
                    if barras % 2:
                        posicion = inicio + 3
                        continue
                    delimitador = nuevo_delimitador
                    estado_cadena_triple = nuevo_estado
                    inicio_cadena_triple = inicio
                    posicion = inicio + 3

            regiones_template_js = []
            estado_template_js = 0
            if self.extension in (".js", ".ts"):
                regiones_template_js, estado_template_js = self._regiones_template_javascript(
                    text, estado_previo
                )

            if estado_cadena_triple:
                self.setCurrentBlockState(estado_cadena_triple)
            elif self.extension in (".js", ".ts"):
                self.setCurrentBlockState(estado_template_js)
            else:
                self.setCurrentBlockState(max(0, profundidad_importacion))

            for regla in self.rules:
                if len(regla) == 2:
                    expression, format_fmt = regla
                    group_idx = 0
                else:
                    expression, format_fmt, group_idx = regla

                if format_fmt == self.fmt_parametro and es_importacion:
                    continue
                if format_fmt == self.fmt_importaciones and not es_importacion:
                    continue

                iterator = expression.globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    # Resaltar respetando el grupo de captura indicado
                    start = match.capturedStart(group_idx)
                    length = match.capturedLength(group_idx)
                    if start >= 0 and length > 0:
                        self.setFormat(start, length, format_fmt)

            if es_importacion:
                for patron in self.patrones_importaciones:
                    iterator = patron.globalMatch(text)
                    while iterator.hasNext():
                        match = iterator.next()
                        captura = match.captured(1)
                        if captura:
                            # Limpia nombres cuando hay 'import a, b' o 'as x'
                            tokens = captura.split(",")
                            for t in tokens:
                                partes = t.strip().split()
                                nombre = partes[-1] if len(partes) == 3 and partes[1] == "as" else (partes[0] if partes else "")
                                if nombre:
                                    self.clases_declaradas.add(nombre)

            texto_declaraciones = text
            if self.extension == ".py":
                rangos_excluidos = []
                for patron_excluido in (self.rule_cadena[0], self.patron_comentario_python):
                    iterator = patron_excluido.globalMatch(text)
                    while iterator.hasNext():
                        match = iterator.next()
                        rangos_excluidos.append((match.capturedStart(), match.capturedEnd()))
                rangos_excluidos.extend(regiones_cadenas_triples)
                if rangos_excluidos:
                    caracteres_codigo = list(text)
                    for inicio, fin in rangos_excluidos:
                        caracteres_codigo[inicio:fin] = " " * (fin - inicio)
                    texto_declaraciones = "".join(caracteres_codigo)
            elif self.extension in (".js", ".ts"):
                rangos_excluidos = []
                iterator = self.patron_exclusion_declaraciones_js.globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    rangos_excluidos.append((match.capturedStart(), match.capturedEnd()))
                rangos_excluidos.extend(regiones_template_js)
                if rangos_excluidos:
                    caracteres_codigo = list(text)
                    for inicio, fin in rangos_excluidos:
                        caracteres_codigo[inicio:fin] = " " * (fin - inicio)
                    texto_declaraciones = "".join(caracteres_codigo)

            for patron in self.patrones_declaracion:
                iterator = patron.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    match = iterator.next()
                    var_nombre = match.captured(1)  # Obtiene el grupo 1 (el nombre)

                    if var_nombre and var_nombre not in self.variables_declaradas:
                        self.variables_declaradas.add(var_nombre)

            if self.extension == ".py":
                iterator = self.patron_funcion_declarada_python.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    self.funciones_declaradas.add(iterator.next().captured(1))

            if self.extension in (".js", ".ts"):
                for patron in (self.patron_funcion_declarada_js, self.patron_funcion_flecha_js):
                    iterator = patron.globalMatch(texto_declaraciones)
                    while iterator.hasNext():
                        self.funciones_declaradas.add(iterator.next().captured(1))

                for patron in (self.patron_parametros_funcion_js, self.patron_parametros_flecha_js):
                    iterator = patron.globalMatch(texto_declaraciones)
                    while iterator.hasNext():
                        parametros = iterator.next().captured(1)
                        for parametro in parametros.split(","):
                            match_parametro = self.patron_nombre_parametro_js.match(parametro)
                            if match_parametro.hasMatch():
                                nombre_parametro = match_parametro.captured(1)
                                self.parametros_declarados.add(nombre_parametro)
                                self.variables_declaradas.add(nombre_parametro)

                iterator = self.patron_parametro_flecha_simple_js.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    nombre_parametro = iterator.next().captured(1)
                    self.parametros_declarados.add(nombre_parametro)
                    self.variables_declaradas.add(nombre_parametro)

            if self.extension == ".py":
                iterator = self.patron_asignacion_multiple.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    match = iterator.next()
                    iterator_destinos = self.patron_identificador_python.globalMatch(match.captured(1))
                    while iterator_destinos.hasNext():
                        self.variables_declaradas.add(iterator_destinos.next().captured(0))

            if self.extension == ".py":
                iterator = self.patron_destinos_for.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    match = iterator.next()
                    iterator_destinos = self.patron_identificador_python.globalMatch(match.captured(1))
                    while iterator_destinos.hasNext():
                        self.variables_declaradas.add(iterator_destinos.next().captured(0))

            for patron in self.patrones_parametros:
                iterator = patron.globalMatch(texto_declaraciones)
                while iterator.hasNext():
                    match = iterator.next()
                    param_nombre = match.captured(0)
                    if param_nombre:
                        self.variables_declaradas.add(param_nombre)

            if self.variables_declaradas:
                iterator = self._patron_nombres(
                    "variables", self.variables_declaradas
                ).globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), self.fmt_variables)

            if self.extension in (".js", ".ts") and self.funciones_declaradas:
                iterator = self._patron_nombres(
                    "funciones", self.funciones_declaradas
                ).globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), self.fmt_funciones)

            if self.clases_declaradas and not es_importacion:
                iterator = self._patron_nombres(
                    "clases", self.clases_declaradas
                ).globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), self.fmt_clase)

            for patron in self.patrones_parametros:
                iterator = patron.globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), self.fmt_parametro)

            if self.extension in (".js", ".ts") and self.parametros_declarados:
                iterator = self._patron_nombres(
                    "parametros", self.parametros_declarados
                ).globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), self.fmt_parametro)

            regex_str, fmt_str = self.rule_cadena
            iterator = regex_str.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()
                if self.extension not in (".js", ".ts") or not text.startswith("`", match.capturedStart()):
                    self.setFormat(match.capturedStart(), match.capturedLength(), fmt_str)

            for regla in self.rules:
                if len(regla) == 2:
                    expression, format_fmt = regla
                    group_idx = 0
                else:
                    expression, format_fmt, group_idx = regla
                if format_fmt != self.fmt_comentario:
                    continue
                iterator = expression.globalMatch(text)
                while iterator.hasNext():
                    match = iterator.next()
                    inicio = match.capturedStart(group_idx)
                    fin = match.capturedEnd(group_idx)
                    iterator_cadenas = regex_str.globalMatch(text)
                    dentro_de_cadena = False
                    while iterator_cadenas.hasNext():
                        cadena = iterator_cadenas.next()
                        if cadena.capturedStart() < fin and cadena.capturedEnd() > inicio:
                            dentro_de_cadena = True
                            break
                    if not dentro_de_cadena:
                        dentro_de_cadena = any(
                            inicio < fin and fin_cadena > inicio
                            for inicio, fin_cadena in regiones_cadenas_triples + regiones_template_js
                        )
                    if not dentro_de_cadena:
                        self.setFormat(inicio, fin - inicio, format_fmt)

            for inicio, fin in regiones_cadenas_triples:
                self.setFormat(inicio, fin - inicio, fmt_str)
            for inicio, fin in regiones_template_js:
                self.setFormat(inicio, fin - inicio, fmt_str)

    #---------------------------------- Asistente Inteligente   ----------------------------------
    def mostrar_asistente_inteligente(self):
        dock_asistente = self.window.findChild(QDockWidget, "AsistenteWidget")
        if dock_asistente:
            dock_asistente.show() 
            dock_asistente.raise_()

    def actualizar_preview_asistente(self):
        html = self.codigo_html_plain_text_edit.toPlainText()
        css = self.codigo_css_plain_text_edit.toPlainText()
        js = self.codigo_js_plain_text_edit.toPlainText()
        documento = (
            "<!doctype html>\n"
            "<html>\n"
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<style>\n{css}\n</style>\n"
            "</head>\n"
            "<center>"
            f"<body>\n{html}\n"
            f"<script>\n{js}\n</script>\n"
            "</body>\n"
            "</center>"
            "</html>"
        )
        self.preview_web_widget.setHtml(documento)

    def cargar_objetos_en_combobox(self):
        db_path = database_path("ISPIDE.db")
        try:
            with sqlite3.connect(db_path) as conexion:
                extensiones = conexion.execute(
                    "SELECT ruta_bd FROM asistente_db WHERE activa = 1"
                ).fetchall()
            for (ruta_ext,) in extensiones:
                try:
                    ruta_ext = database_path(ruta_ext)
                    with sqlite3.connect(ruta_ext) as ext_conn:
                        filas = ext_conn.execute(
                            "SELECT nombre FROM objetos"
                        ).fetchall()
                        nombres_objetos = [fila[0] for fila in filas]
                except Exception as e:
                    print(f"Error al leer la extensión {ruta_ext}: {e}")
                if nombres_objetos:
                    self.objeto_select_combo_box.addItems(nombres_objetos)
        except Exception as e:
            print(f"Error al consultar la BD principal: {e}")
        finally:
            conexion.close()

    def on_objeto_seleccionado(self, index):
        objeto_nombre = self.objeto_select_combo_box.currentText()
        # Agrega la lógica requerida al seleccionar un objeto en el asistente
        if objeto_nombre:
            print(f"Objeto seleccionado: {objeto_nombre}")
            # Aquí puedes agregar la lógica para manejar el objeto seleccionado
        db_path = database_path("ISPIDE.db")
        propiedades = []
        try:
            with sqlite3.connect(db_path) as conexion:
                extensiones = conexion.execute(
                    "SELECT ruta_bd FROM asistente_db WHERE activa = 1"
                ).fetchall()
            plantillas_objeto = None
            for (ruta_ext,) in extensiones:
                try:
                    ruta_ext = database_path(ruta_ext)
                    with sqlite3.connect(ruta_ext) as ext_conn:
                        plantillas = ext_conn.execute(
                            """SELECT plantilla_html, plantilla_css, plantilla_js
                               FROM objetos
                               WHERE nombre = ?;""",
                            (objeto_nombre,)
                        ).fetchone()
                        if plantillas:
                            plantillas_objeto = dict(
                                zip(("html", "css", "js"), plantillas)
                            )
                        filas = ext_conn.execute(
                            """SELECT 
                                    p.nombre, 
                                    p.tipo, 
                                    p.fragmento_codigo, 
                                    p.lenguaje
                                FROM objetos o
                                INNER JOIN `obj-prop` op ON o.id = op.`id-obj`
                                INNER JOIN propiedades p ON op.`id-prop` = p.id
                                WHERE o.nombre = ?;
                            """,(objeto_nombre,)
                        ).fetchall()
                        propiedades.extend(filas)
                except Exception as e:
                    print(f"Error al leer la extensión {ruta_ext}: {e}")
            self.construir_formulario_dinamico(propiedades, plantillas_objeto)
        except Exception as e:
            print(f"Error al consultar la BD principal: {e}")
        finally:
            conexion.close()

    def construir_formulario_dinamico(self, propiedades, plantillas_objeto=None):
        formularios_anteriores = getattr(self, "_formularios_asistente", [])
        for formulario in formularios_anteriores:
            formulario.setParent(None)
            formulario.deleteLater()

        formularios = {"html": [], "css": [], "js": []}
        valores = {}
        controles_color = {}

        for indice, propiedad in enumerate(propiedades):
            if len(propiedad) != 4:
                continue

            nombre, tipo, fragmento, lenguaje = propiedad
            lenguaje = str(lenguaje or "").strip().lower()
            tipo = str(tipo or "").strip().lower()
            if lenguaje not in formularios:
                continue

            formularios[lenguaje].append(
                (indice, str(nombre or ""), tipo, str(fragmento or ""))
            )
            valores[indice] = ""

        layouts = {
            "html": self.widget_formulario_html.layout(),
            "css": self.widget_formulario_css.layout(),
            "js": self.widget_formulario_js.layout(),
        }
        salidas = {
            "html": self.codigo_html_plain_text_edit,
            "css": self.codigo_css_plain_text_edit,
            "js": self.codigo_js_plain_text_edit,
        }
        nuevos_formularios = []

        def actualizar_codigo():
            nombre_objeto = self.nombre_line_edit.text().strip()
            fragmentos_por_lenguaje = {}
            for lenguaje, propiedades_del_lenguaje in formularios.items():
                fragmentos = []
                for indice, _, _, plantilla in propiedades_del_lenguaje:
                    valor = valores[indice]
                    if not valor:
                        continue
                    if lenguaje == "css":
                        plantilla = plantilla.replace('="{var}"', ": {var}")
                        plantilla = plantilla.replace("= {var}", ": {var}")
                    fragmentos.append(
                        plantilla.replace("{var}", valor).replace("{nombre}", nombre_objeto)
                    )
                separador = " " if lenguaje == "html" else "\n"
                fragmentos_por_lenguaje[lenguaje] = separador.join(fragmentos)

            if plantillas_objeto:
                reemplazos = {
                    "nombre": nombre_objeto,
                    "cont_html": fragmentos_por_lenguaje["html"],
                    "cont_css": fragmentos_por_lenguaje["css"],
                    "cont_js": fragmentos_por_lenguaje["js"],
                }
                for lenguaje, salida in salidas.items():
                    plantilla_objeto = plantillas_objeto.get(lenguaje)
                    if plantilla_objeto:
                        codigo = plantilla_objeto
                        if lenguaje == "css":
                            codigo = codigo.replace(". {nombre}", ".{nombre}")
                        for marcador, valor in reemplazos.items():
                            codigo = codigo.replace(f"{{{marcador}}}", valor)
                        salida.setPlainText(codigo)
                    else:
                        salida.setPlainText(fragmentos_por_lenguaje[lenguaje])
            else:
                for lenguaje, salida in salidas.items():
                    salida.setPlainText(fragmentos_por_lenguaje[lenguaje])

        def actualizar_valor(indice, valor):
            valores[indice] = str(valor)
            actualizar_codigo()

        def seleccionar_color(indice):
            color = QColorDialog.getColor(parent=self.window)
            if not color.isValid():
                return
            valor = color.name()
            valores[indice] = valor
            control = controles_color[indice]
            control.setText(valor)
            control.setStyleSheet(f"background-color: {valor};")
            actualizar_codigo()

        def seleccionar_archivo(indice, control):
            archivo, _ = QFileDialog.getOpenFileName(
                self.window,
                "Seleccionar archivo para recursos",
                "",
                "Todos los archivos (*)",
            )
            if not archivo:
                return
            if not os.path.isfile(archivo):
                QMessageBox.warning(
                    self.window,
                    "Archivo no válido",
                    "Selecciona un archivo, no una carpeta.",
                )
                return

            directorio_proyecto = self._directorio_proyecto_actual
            if not directorio_proyecto or not os.path.isdir(directorio_proyecto):
                QMessageBox.warning(
                    self.window,
                    "Proyecto no abierto",
                    "Abre o crea un proyecto antes de seleccionar un recurso.",
                )
                return

            carpeta_recursos = os.path.join(directorio_proyecto, "recursos")
            try:
                os.makedirs(carpeta_recursos, exist_ok=True)
                nombre_archivo = os.path.basename(archivo)
                destino = os.path.join(carpeta_recursos, nombre_archivo)
                if os.path.normcase(os.path.abspath(archivo)) != os.path.normcase(
                    os.path.abspath(destino)
                ):
                    nombre_base, extension = os.path.splitext(nombre_archivo)
                    numero = 1
                    while os.path.exists(destino):
                        destino = os.path.join(
                            carpeta_recursos,
                            f"{nombre_base}_{numero}{extension}",
                        )
                        numero += 1
                    shutil.copy2(archivo, destino)

                ruta_recurso = os.path.relpath(
                    destino, directorio_proyecto
                ).replace(os.sep, "/")
            except OSError as error:
                QMessageBox.critical(
                    self.window,
                    "Error al copiar el archivo",
                    f"No se pudo copiar el archivo a la carpeta recursos:\n{error}",
                )
                return

            control.setText(ruta_recurso)
            control.setToolTip(ruta_recurso)
            actualizar_valor(indice, ruta_recurso)

        for lenguaje, propiedades_del_lenguaje in formularios.items():
            if not propiedades_del_lenguaje:
                salidas[lenguaje].clear()
                continue

            contenedor = QWidget()
            formulario = QFormLayout(contenedor)
            nuevos_formularios.append(contenedor)

            for indice, nombre, tipo, _fragmento in propiedades_del_lenguaje:
                tipo_base, separador, opciones_configuradas = tipo.partition(":")
                if tipo_base in ("codigo", "multilinea", "area_texto"):
                    control = QPlainTextEdit()
                    control.setPlaceholderText(f"Ingresa el código para {nombre}")
                    control.setFixedHeight(70)
                    control.textChanged.connect(
                        lambda indice=indice, control=control: actualizar_valor(
                            indice, control.toPlainText()
                        )
                    )
                elif tipo_base == "color":
                    control = QPushButton("Seleccionar color")
                    controles_color[indice] = control
                    control.clicked.connect(
                        lambda _checked=False, indice=indice: seleccionar_color(indice)
                    )
                elif tipo_base in ("texto", "email", "url", "password"):
                    control = QLineEdit()
                    control.setPlaceholderText(f"Ingresa {nombre}")
                    if tipo_base == "email":
                        control.setPlaceholderText("nombre@ejemplo.com")
                    elif tipo_base == "url":
                        control.setPlaceholderText("https://ejemplo.com")
                    elif tipo_base == "password":
                        control.setEchoMode(QLineEdit.Password)
                    control.textChanged.connect(
                        lambda valor, indice=indice: actualizar_valor(
                            indice, valor
                        )
                    )
                elif tipo_base in ("booleano", "boolean", "bool"):
                    control = QComboBox()
                    control.addItems(["true", "false"])
                    control.setCurrentIndex(-1)
                    control.currentIndexChanged.connect(
                        lambda indice_opcion, indice=indice, control=control: actualizar_valor(
                            indice,
                            control.itemText(indice_opcion)
                            if indice_opcion >= 0
                            else "",
                        )
                    )
                elif tipo_base in ("checkbox", "casilla", "casilla_verificacion"):
                    control = QCheckBox()
                    control.toggled.connect(
                        lambda marcado, indice=indice: actualizar_valor(
                            indice, "true" if marcado else ""
                        )
                    )
                elif tipo_base in ("archivo", "file", "recurso"):
                    control = QPushButton("Seleccionar archivo")
                    control.clicked.connect(
                        lambda _checked=False, indice=indice, control=control: seleccionar_archivo(
                            indice, control
                        )
                    )
                elif tipo_base in ("enumeracion", "enum"):
                    control = QSpinBox()
                    control.setRange(-1, 9999)
                    control.setSpecialValueText("Selecciona...")
                    control.setValue(-1)
                    control.valueChanged.connect(
                        lambda valor, indice=indice: actualizar_valor(
                            indice, "" if valor == -1 else valor
                        )
                    )
                elif tipo_base in ("entero", "numero", "numerico", "integer", "int", "number"):
                    control = QSpinBox()
                    control.setRange(-1000000, 1000000)
                    control.valueChanged.connect(
                        lambda valor, indice=indice: actualizar_valor(
                            indice, valor
                        )
                    )
                    actualizar_valor(indice, control.value())
                elif tipo_base in ("decimal", "flotante", "float"):
                    control = QDoubleSpinBox()
                    control.setRange(-1000000, 1000000)
                    control.setDecimals(4)
                    control.valueChanged.connect(
                        lambda valor, indice=indice: actualizar_valor(
                            indice, f"{valor:g}"
                        )
                    )
                    actualizar_valor(indice, f"{control.value():g}")
                elif tipo_base in ("opciones", "lista", "select"):
                    control = QComboBox()
                    opciones = [
                        opcion.strip()
                        for opcion in opciones_configuradas.split("|")
                        if opcion.strip()
                    ] if separador else []
                    if opciones:
                        control.addItems(opciones)
                    else:
                        control.setEnabled(False)
                        control.setToolTip(
                            "Define opciones en el tipo, por ejemplo: "
                            "opciones:pequeño|mediano|grande"
                        )
                    control.setCurrentIndex(-1)
                    control.currentIndexChanged.connect(
                        lambda indice_opcion, indice=indice, control=control: actualizar_valor(
                            indice,
                            control.itemText(indice_opcion)
                            if indice_opcion >= 0
                            else "",
                        )
                    )
                elif tipo_base in ("fecha", "date"):
                    control = QDateEdit()
                    control.setCalendarPopup(True)
                    control.setDisplayFormat("yyyy-MM-dd")
                    control.dateChanged.connect(
                        lambda fecha, indice=indice: actualizar_valor(
                            indice, fecha.toString("yyyy-MM-dd")
                        )
                    )
                    actualizar_valor(
                        indice, control.date().toString("yyyy-MM-dd")
                    )
                elif tipo_base in ("hora", "time"):
                    control = QTimeEdit()
                    control.setDisplayFormat("HH:mm:ss")
                    control.timeChanged.connect(
                        lambda hora, indice=indice: actualizar_valor(
                            indice, hora.toString("HH:mm:ss")
                        )
                    )
                    actualizar_valor(
                        indice, control.time().toString("HH:mm:ss")
                    )
                elif tipo_base in ("deslizador", "slider", "rango"):
                    # Control deslizante horizontal de 0 a 100
                    control = QSlider(Qt.Horizontal)
                    control.setRange(0, 100)
                    control.setValue(100) # Por defecto al máximo
                    
                    # Conectamos para que actualice el valor en tiempo real
                    # Dividimos entre 100 en la función emisora si vas a usar opacidad (0.0 a 1.0)
                    control.valueChanged.connect(
                        lambda valor, indice=indice: actualizar_valor(
                            indice, f"{valor / 100:g}"
                        )
                    )
                    actualizar_valor(indice, f"{control.value() / 100:g}")
                else:
                    continue

                formulario.addRow(f"{nombre}:", control)
                if tipo_base == "color":
                    valores[indice] = ""

            layouts[lenguaje].addWidget(contenedor)

        anterior_actualizador = getattr(self, "_actualizar_codigo_asistente", None)
        if anterior_actualizador is not None:
            self.nombre_line_edit.textChanged.disconnect(anterior_actualizador)
        self._actualizar_codigo_asistente = actualizar_codigo
        self.nombre_line_edit.textChanged.connect(actualizar_codigo)
        self._formularios_asistente = nuevos_formularios
        actualizar_codigo()

    def insertar_codigo_generado_en_archivo(self, ruta_archivo, codigo, nombre_lenguaje):
        if not ruta_archivo or not codigo or not codigo.strip():
            return False

        opciones = [
            "Al inicio del archivo",
            "Al final del archivo",
            "En la posición del cursor",
            "En una línea específica",
            "Seleccionar zona dentro del archivo",
        ]
        opcion, ok = QInputDialog.getItem(
            self.window,
            "Insertar código generado",
            f"¿Dónde quieres colocar el código de {nombre_lenguaje} en\n{os.path.basename(ruta_archivo)}?",
            opciones,
            current=0,
            editable=False,
        )
        if not ok:
            return False

        def insertar_en_editor(editor, texto):
            cursor = editor.textCursor()
            contenido = editor.toPlainText()

            if opcion == "Al inicio del archivo":
                editor.setPlainText(texto.rstrip() + ("\n\n" if contenido.strip() else "\n") + contenido)
            elif opcion == "Al final del archivo":
                if contenido and not contenido.endswith("\n"):
                    texto_insertar = "\n\n" + texto.rstrip()
                else:
                    texto_insertar = texto.rstrip()
                cursor.movePosition(QTextCursor.End)
                editor.setTextCursor(cursor)
                editor.insertPlainText(texto_insertar)
            elif opcion == "En la posición del cursor":
                editor.insertPlainText(texto.rstrip())
            elif opcion == "En una línea específica":
                numero_linea, ok_linea = QInputDialog.getInt(
                    self.window,
                    "Insertar en línea",
                    "Ingresa la línea en la que quieres insertar el código:",
                    1,
                    1,
                    max(1, editor.blockCount()),
                    1,
                )
                if not ok_linea:
                    return False
                bloque = editor.document().findBlockByNumber(max(0, numero_linea - 1))
                cursor.setPosition(bloque.position())
                editor.setTextCursor(cursor)
                editor.insertPlainText(texto.rstrip() + "\n")
            else:
                zona, ok_zona = QInputDialog.getText(
                    self.window,
                    "Zona de inserción",
                    "Escribe una etiqueta, texto o fragmento del archivo para ubicar la zona (ej: <body>, <header>, .card, miSeccion):",
                    text="<body>",
                )
                if not ok_zona or not zona.strip():
                    return False
                zona = zona.strip()
                indice = contenido.find(zona)
                if indice == -1:
                    QMessageBox.warning(self.window, "Zona no encontrada", f"No encontré esa zona dentro del archivo abierto: '{zona}'")
                    return False

                posicion_zona, ok_posicion = QInputDialog.getItem(
                    self.window,
                    "Ubicación respecto a la zona",
                    "¿Dónde quieres insertar el código respecto a esa zona?",
                    ["Antes de la zona", "Después de la zona", "Reemplazar la zona", "Al final del archivo"],
                    current=0,
                    editable=False,
                )
                if not ok_posicion:
                    return False

                if posicion_zona == "Antes de la zona":
                    cursor.setPosition(indice)
                    editor.setTextCursor(cursor)
                    editor.insertPlainText(texto.rstrip() + "\n\n")
                elif posicion_zona == "Después de la zona":
                    cursor.setPosition(indice + len(zona))
                    editor.setTextCursor(cursor)
                    editor.insertPlainText("\n\n" + texto.rstrip())
                elif posicion_zona == "Reemplazar la zona":
                    cursor.setPosition(indice)
                    cursor.setPosition(indice + len(zona), QTextCursor.KeepAnchor)
                    cursor.insertText(texto.rstrip())
                else:
                    cursor.movePosition(QTextCursor.End)
                    editor.setTextCursor(cursor)
                    editor.insertPlainText("\n\n" + texto.rstrip())
            editor.setFocus()
            return True
        editor_actual = self.editor_de_codigo_tab.currentWidget()
        if isinstance(editor_actual, QPlainTextEdit) and getattr(editor_actual, "ruta_archivo", None) == ruta_archivo:
            return insertar_en_editor(editor_actual, codigo)

        try:
            with open(ruta_archivo, "r", encoding="utf-8") as archivo:
                contenido = archivo.read()
        except Exception as e:
            QMessageBox.warning(self.window, "Error", f"No se pudo leer el archivo: {e}")
            return False

        if opcion == "Al inicio del archivo":
            nuevo_contenido = codigo.rstrip() + ("\n\n" if contenido.strip() else "\n") + contenido
        elif opcion == "Al final del archivo":
            if contenido and not contenido.endswith("\n"):
                nuevo_contenido = contenido + "\n\n" + codigo.rstrip()
            else:
                nuevo_contenido = contenido + codigo.rstrip()
        elif opcion == "En la posición del cursor":
            nuevo_contenido = contenido + "\n\n" + codigo.rstrip()
        elif opcion == "En una línea específica":
            codigo_a_insertar = codigo.rstrip() + "\n"
            lineas = contenido.splitlines(True)
            numero_linea, ok_linea = QInputDialog.getInt(
                self.window,
                "Insertar en línea",
                "Ingresa la línea en la que quieres insertar el código:",
                1,
                1,
                max(1, len(lineas)),
                1,
            )
            if not ok_linea:
                return False
            indice = max(0, min(len(lineas), numero_linea - 1))
            nuevo_contenido = "".join(lineas[:indice]) + codigo_a_insertar + "".join(lineas[indice:])
        else:
            zona, ok_zona = QInputDialog.getText(
                self.window,
                "Zona de inserción",
                "Escribe una etiqueta, texto o fragmento del archivo para ubicar la zona (ej: <body>, <header>, .card, miSeccion):",
                text="<body>",
            )
            if not ok_zona or not zona.strip():
                return False
            zona = zona.strip()
            indice = contenido.find(zona)
            if indice == -1:
                QMessageBox.warning(self.window, "Zona no encontrada", f"No encontré esa zona dentro del archivo: '{zona}'")
                return False

            posicion_zona, ok_posicion = QInputDialog.getItem(
                self.window,
                "Ubicación respecto a la zona",
                "¿Dónde quieres insertar el código respecto a esa zona?",
                ["Antes de la zona", "Después de la zona", "Reemplazar la zona", "Al final del archivo"],
                current=0,
                editable=False,
            )
            if not ok_posicion:
                return False

            if posicion_zona == "Antes de la zona":
                nuevo_contenido = contenido[:indice] + codigo.rstrip() + "\n\n" + contenido[indice:]
            elif posicion_zona == "Después de la zona":
                nuevo_contenido = contenido[:indice + len(zona)] + "\n\n" + codigo.rstrip() + contenido[indice + len(zona):]
            elif posicion_zona == "Reemplazar la zona":
                nuevo_contenido = contenido[:indice] + codigo.rstrip() + contenido[indice + len(zona):]
            else:
                nuevo_contenido = contenido + "\n\n" + codigo.rstrip()

        try:
            with open(ruta_archivo, "w", encoding="utf-8") as archivo:
                archivo.write(nuevo_contenido)
            return True
        except Exception as e:
            QMessageBox.warning(self.window, "Error", f"No se pudo guardar el archivo: {e}")
            return False

    def finalizar_construccion(self):
        #html
        archivoshtml= self.obtener_archivos(".html")
        nombres_archivos = [Path(ruta).name for ruta in archivoshtml]
        # Crear un diccionario para mapear el nombre con su ruta completa
        mapa_archivos = {Path(ruta).name: ruta for ruta in archivoshtml}
        # Mostrar el QInputDialog en modo de selección de elementos
        archivo_seleccionado, ok = QInputDialog.getItem(
            self.window,
            "Seleccionar archivo HTML",
            "Elige un archivo HTML del proyecto:",
            nombres_archivos,
            current=0,
            editable=False
        )
        # Si el usuario selecciona uno y presiona OK, retornamos su ruta completa (o hacemos algo con él)
        if ok and archivo_seleccionado:
            ruta_completa = mapa_archivos[archivo_seleccionado]
            self.abrir_archivo_en_tab(ruta_completa)
            codigo_generado = self.codigo_html_plain_text_edit.toPlainText()
            if codigo_generado.strip():
                self.insertar_codigo_generado_en_archivo(ruta_completa, codigo_generado, "HTML")

        #css
        archivoscss= self.obtener_archivos(".css")
        nombres_archivos = [Path(ruta).name for ruta in archivoscss]
        # Crear un diccionario para mapear el nombre con su ruta completa
        mapa_archivos = {Path(ruta).name: ruta for ruta in archivoscss}
        # Mostrar el QInputDialog en modo de selección de elementos
        archivo_seleccionado, ok = QInputDialog.getItem(
            self.window,
            "Seleccionar archivo CSS",
            "Elige un archivo CSS del proyecto:",
            nombres_archivos,
            current=0,
            editable=False
        )
        # Si el usuario selecciona uno y presiona OK, retornamos su ruta completa (o hacemos algo con él)
        if ok and archivo_seleccionado:
            ruta_completa = mapa_archivos[archivo_seleccionado]
            self.abrir_archivo_en_tab(ruta_completa)
            codigo_generado = self.codigo_css_plain_text_edit.toPlainText()
            if codigo_generado.strip():
                self.insertar_codigo_generado_en_archivo(ruta_completa, codigo_generado, "CSS")

        #js
        archivosjs= self.obtener_archivos(".js")
        nombres_archivos = [Path(ruta).name for ruta in archivosjs]
        # Crear un diccionario para mapear el nombre con su ruta completa
        mapa_archivos = {Path(ruta).name: ruta for ruta in archivosjs}
        # Mostrar el QInputDialog en modo de selección de elementos
        archivo_seleccionado, ok = QInputDialog.getItem(
            self.window,
            "Seleccionar archivo JavaScript",
            "Elige un archivo JavaScript del proyecto:",
            nombres_archivos,
            current=0,
            editable=False
        )
        # Si el usuario selecciona uno y presiona OK, retornamos su ruta completa (o hacemos algo con él)
        if ok and archivo_seleccionado:
            ruta_completa = mapa_archivos[archivo_seleccionado]
            self.abrir_archivo_en_tab(ruta_completa)
            codigo_generado = self.codigo_js_plain_text_edit.toPlainText()
            if codigo_generado.strip():
                self.insertar_codigo_generado_en_archivo(ruta_completa, codigo_generado, "JavaScript")
        return None

    def obtener_archivos(self, extension):
        ruta_raiz = self.model.rootPath()
        if not ruta_raiz or not os.path.exists(ruta_raiz):
            return[]
        ext = extension.lower()
        if not ext.startswith("."):
            ext = "." + ext
        directorio=Path(ruta_raiz)
        archivos_encontrados= [str(archivo) for archivo in directorio.rglob(f"*{ext}")if archivo.is_file()]
        return archivos_encontrados     

    #----------------------------------    Consola   ----------------------------------
    def mostrar_consola(self):
        dock_asistente = self.window.findChild(QDockWidget, "ConsolaWidget")
        if dock_asistente:
            dock_asistente.show() 
            dock_asistente.raise_()

    def _actualizar_estado_consola(self, estado):
        if self.consola_estado_label:
            self.consola_estado_label.setText(estado)

    def _actualizar_etiqueta_directorio_consola(self, directorio):
        if self.directorio_consola_label:
            self.directorio_consola_label.setText(f"Directorio: {directorio}")
            self.directorio_consola_label.setToolTip(directorio)

    def _iniciar_shell_consola(self):
        if (
            self._consola_cerrando
            or self.proceso_shell_consola.state() != QProcess.NotRunning
        ):
            return
        self._actualizar_estado_consola("Iniciando terminal...")
        entorno = dict(os.environ)
        if sys.platform == "win32":
            entorno["PROMPT"] = f"{self._shell_consola_marcador_prompt}$P$G"
            programa = entorno.get("COMSPEC", "cmd.exe")
            argumentos = ["/Q", "/D", "/K", "chcp 65001>nul"]
        else:
            bash = shutil.which("bash")
            shell = bash or shutil.which("sh") or (
                "/bin/sh" if os.path.isfile("/bin/sh") else None
            )
            if not shell:
                self._escribir_en_consola(
                    "No se encontró bash ni sh para iniciar la consola.\n",
                    "stderr",
                )
                return
            entorno["PS1"] = f"{self._shell_consola_marcador_prompt}$PWD> "
            entorno["TERM"] = "dumb"
            if os.path.basename(shell) == "bash":
                argumentos_shell = ["--noprofile", "--norc", "-i"]
            else:
                argumentos_shell = ["-i"]
            lanzador = shutil.which("setsid")
            if lanzador:
                programa = lanzador
                argumentos = [shell, *argumentos_shell]
                self._shell_consola_grupo_propio = True
            else:
                programa = shell
                argumentos = argumentos_shell
                self._shell_consola_grupo_propio = False

        self.proceso_shell_consola.setEnvironment(
            [f"{clave}={valor}" for clave, valor in entorno.items()]
        )
        directorio = self._consola_directorio_inicial
        if not os.path.isdir(directorio):
            directorio = os.getcwd()
        self.proceso_shell_consola.setWorkingDirectory(directorio)
        self.proceso_shell_consola.start(programa, argumentos)

    def _actualizar_directorio_consola(self, directorio):
        if not directorio or not os.path.isdir(directorio):
            return
        self._consola_directorio_inicial = directorio
        self._actualizar_etiqueta_directorio_consola(directorio)
        if self.proceso_shell_consola.state() == QProcess.Running:
            if sys.platform == "win32":
                ruta = directorio.replace('"', '""')
                comando = f'cd /d "{ruta}"'
                fin_linea = "\r\n"
            else:
                comando = f"cd {shlex.quote(directorio)}"
                fin_linea = "\n"
            self.proceso_shell_consola.write(
                f"{comando}{fin_linea}".encode("utf-8")
            )
            self._shell_consola_activo = True

    def manejar_salida_shell_consola(self):
        datos = bytes(self.proceso_shell_consola.readAllStandardOutput())
        texto = datos.decode("utf-8", errors="replace")
        self._shell_consola_salida_pendiente += texto
        marcador = self._shell_consola_marcador_prompt

        while self._shell_consola_salida_pendiente:
            posicion_marcador = self._shell_consola_salida_pendiente.find(
                marcador
            )
            if posicion_marcador >= 0:
                salida = self._shell_consola_salida_pendiente[:posicion_marcador]
                resto = self._shell_consola_salida_pendiente[
                    posicion_marcador + len(marcador):
                ]
                fin_prompt = resto.find(">")
                if fin_prompt < 0:
                    if salida:
                        self._escribir_en_consola(salida, "stdout")
                    self._shell_consola_salida_pendiente = marcador + resto
                    return
                if salida:
                    self._escribir_en_consola(salida, "stdout")
                prompt = resto[:fin_prompt + 1]
                self._consola_ultimo_prompt = prompt
                directorio_prompt = prompt.rstrip(">").strip()
                if os.path.isdir(directorio_prompt):
                    self._consola_directorio_inicial = directorio_prompt
                    self._actualizar_etiqueta_directorio_consola(
                        directorio_prompt
                    )
                self._actualizar_estado_consola("Terminal lista")
                self._escribir_en_consola(prompt, "stdout")
                self._shell_consola_activo = False
                self._shell_consola_salida_pendiente = resto[fin_prompt + 1:]
                continue

            prefijo_parcial = 0
            maximo = min(len(marcador) - 1, len(self._shell_consola_salida_pendiente))
            for longitud in range(maximo, 0, -1):
                if self._shell_consola_salida_pendiente.endswith(
                    marcador[:longitud]
                ):
                    prefijo_parcial = longitud
                    break
            if prefijo_parcial:
                salida = self._shell_consola_salida_pendiente[:-prefijo_parcial]
                self._shell_consola_salida_pendiente = (
                    self._shell_consola_salida_pendiente[-prefijo_parcial:]
                )
            else:
                salida = self._shell_consola_salida_pendiente
                self._shell_consola_salida_pendiente = ""
            if salida:
                self._escribir_en_consola(salida, "stdout")

    def manejar_error_shell_consola(self):
        datos = bytes(self.proceso_shell_consola.readAllStandardError())
        texto = datos.decode("utf-8", errors="replace")
        self._escribir_en_consola(texto, "stderr")

    def manejar_error_inicio_shell_consola(self, error):
        if error == QProcess.FailedToStart:
            self._actualizar_estado_consola("Error al iniciar terminal")
            nombre_shell = "CMD" if sys.platform == "win32" else "la shell"
            self._escribir_en_consola(
                f"No se pudo iniciar {nombre_shell}: "
                f"{self.proceso_shell_consola.errorString()}\n",
                "stderr",
            )

    def shell_consola_finalizado(self, exit_code, exit_status):
        if self._consola_cerrando:
            return
        self._shell_consola_activo = False
        if self._shell_consola_salida_pendiente:
            salida = self._shell_consola_salida_pendiente.replace(
                self._shell_consola_marcador_prompt, ""
            )
            self._shell_consola_salida_pendiente = ""
            self._escribir_en_consola(salida, "stdout")
        if self._shell_consola_interrumpiendo:
            self._escribir_en_consola(
                "\n[comando de consola interrumpido]\n", "warning"
            )
            self._shell_consola_interrumpiendo = False
            self._actualizar_estado_consola("Reiniciando terminal...")
            QTimer.singleShot(0, self._iniciar_shell_consola)
        elif exit_status == QProcess.NormalExit:
            self._actualizar_estado_consola("Terminal detenida")
            self._escribir_en_consola(
                f"\n[La shell finalizó con código {exit_code}]\n", "warning"
            )
        else:
            self._actualizar_estado_consola("Terminal finalizada con error")
            self._escribir_en_consola(
                "\n[La shell finalizó inesperadamente]\n", "stderr"
            )

    def _entrada_actual_consola(self):
        cursor = QTextCursor(self.consola_text_edit.document())
        limite = self._limite_cursor_consola()
        self._consola_inicio_entrada = min(
            max(0, self._consola_inicio_entrada), limite
        )
        cursor.setPosition(self._consola_inicio_entrada)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        return cursor.selectedText().replace("\u2029", "\n")

    def _reemplazar_entrada_consola(self, texto):
        cursor = QTextCursor(self.consola_text_edit.document())
        self._consola_inicio_entrada = min(
            max(0, self._consola_inicio_entrada),
            self._limite_cursor_consola(),
        )
        cursor.setPosition(self._consola_inicio_entrada)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.insertText(texto)
        self.consola_text_edit.setTextCursor(cursor)
        self.consola_text_edit.ensureCursorVisible()

    def _enviar_comando_shell(self, comando):
        if self._consola_cerrando:
            return
        if self.proceso_shell_consola.state() == QProcess.NotRunning:
            self._iniciar_shell_consola()
        if self.proceso_shell_consola.state() in (
            QProcess.Running,
            QProcess.Starting,
        ):
            self._shell_consola_activo = bool(comando.strip())
            if comando.strip():
                self._actualizar_estado_consola("Ejecutando comando...")
            fin_linea = "\r\n" if sys.platform == "win32" else "\n"
            comando = comando.replace("\r\n", "\n").replace("\r", "\n")
            self.proceso_shell_consola.write(
                (comando.replace("\n", fin_linea) + fin_linea).encode("utf-8")
            )

    def _enviar_entrada_consola(self):
        if not self.consola_text_edit:
            return
        cursor = self.consola_text_edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.consola_text_edit.setTextCursor(cursor)
        comando = self._entrada_actual_consola()
        cursor.insertText("\n")
        self.consola_text_edit.setTextCursor(cursor)
        self._consola_inicio_entrada = cursor.position()

        if comando.strip():
            if not self._consola_historial or self._consola_historial[-1] != comando:
                self._consola_historial.append(comando)
                self._consola_historial = self._consola_historial[-100:]
            self._consola_historial_posicion = len(self._consola_historial)
        self._consola_historial_borrador = ""

        if comando.strip().lower() in ("cls", "clear"):
            self.limpiar_consola()
            return
        self._enviar_comando_shell(comando)

    def _navegar_historial_consola(self, direccion):
        if not self._consola_historial:
            return
        if self._consola_historial_posicion == len(self._consola_historial):
            self._consola_historial_borrador = self._entrada_actual_consola()
        nueva_posicion = max(
            0,
            min(
                len(self._consola_historial),
                self._consola_historial_posicion + direccion,
            ),
        )
        if nueva_posicion == self._consola_historial_posicion:
            return
        self._consola_historial_posicion = nueva_posicion
        if nueva_posicion == len(self._consola_historial):
            texto = self._consola_historial_borrador
        else:
            texto = self._consola_historial[nueva_posicion]
        self._reemplazar_entrada_consola(texto)

    def eventFilter(self, watched, event):
        if (
            watched is getattr(self, "window", None)
            and event.type() == QEvent.Close
        ):
            self._cerrar_procesos_consola()
            return False
        if (
            watched is self.consola_text_edit
            and event.type() == QEvent.KeyPress
        ):
            limite = self._limite_cursor_consola()
            self._consola_inicio_entrada = min(
                max(0, self._consola_inicio_entrada), limite
            )
            return self._procesar_tecla_consola(event)
        return False

    def _procesar_tecla_consola(self, event):
        cursor = self.consola_text_edit.textCursor()
        inicio = self._consola_inicio_entrada
        modificadores = event.modifiers()
        tecla = event.key()

        if tecla == Qt.Key_C and modificadores & Qt.ControlModifier:
            self.interrumpir_o_copiar_consola()
            return True
        if tecla == Qt.Key_V and modificadores & Qt.ControlModifier:
            texto = QApplication.clipboard().text()
            cursor.movePosition(QTextCursor.End)
            cursor.insertText(texto)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_A and modificadores & Qt.ControlModifier:
            cursor.setPosition(self.consola_text_edit.document().characterCount() - 1)
            cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            if cursor.selectionStart() < inicio:
                cursor.setPosition(inicio)
                cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla in (Qt.Key_Return, Qt.Key_Enter):
            self._enviar_entrada_consola()
            return True
        if tecla == Qt.Key_Up:
            self._navegar_historial_consola(-1)
            return True
        if tecla == Qt.Key_Down:
            self._navegar_historial_consola(1)
            return True

        if cursor.selectionStart() < inicio:
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.End)
        posicion = cursor.position()
        if tecla == Qt.Key_Home:
            cursor.setPosition(inicio)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_End:
            cursor.movePosition(QTextCursor.End)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_Left:
            if cursor.hasSelection():
                cursor.setPosition(cursor.selectionStart())
            elif posicion > inicio:
                cursor.movePosition(QTextCursor.Left)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_Right:
            if cursor.hasSelection():
                cursor.setPosition(cursor.selectionEnd())
            elif posicion < self.consola_text_edit.document().characterCount() - 1:
                cursor.movePosition(QTextCursor.Right)
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_Backspace:
            if cursor.hasSelection():
                cursor.removeSelectedText()
            elif posicion > inicio:
                cursor.deletePreviousChar()
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if tecla == Qt.Key_Delete:
            if cursor.hasSelection():
                cursor.removeSelectedText()
            elif posicion >= inicio:
                cursor.deleteChar()
            self.consola_text_edit.setTextCursor(cursor)
            return True
        if (
            event.text()
            and not modificadores
            & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        ):
            cursor.insertText(event.text())
            self.consola_text_edit.setTextCursor(cursor)
            return True
        return False

    def ejecutar_en_consola(self):
        if self.proceso_consola.state() == QProcess.Running:
            self.proceso_consola.kill()
            self.proceso_consola.waitForFinished(1000)
        self._consola_interrumpiendo = False
        self._preview_url_pendiente = None
        self._salida_preview_pendiente = ""
        editor_actual = self.editor_de_codigo_tab.currentWidget()
        ruta_archivo = getattr(editor_actual, "ruta_archivo", None)
        if not ruta_archivo or not os.path.exists(ruta_archivo):
            if self.consola_text_edit:
                self._escribir_en_consola(
                    "No hay ningun archivo abierto para ejecutar.\n", "warning"
                )
            return
        try:
            with open(ruta_archivo, "w", encoding="utf-8") as archivo:
                archivo.write(editor_actual.toPlainText())
        except OSError as error:
            self._escribir_en_consola(
                f"No se pudo guardar el archivo antes de ejecutarlo: {error}\n",
                "stderr",
            )
            return

        extension = os.path.splitext(ruta_archivo)[1].lower()
        if extension in (".html", ".htm"):
            self._mostrar_preview_archivo(ruta_archivo)
            return

        if extension == ".php":
            self._iniciar_preview_php(ruta_archivo)
            return

        if extension == ".css":
            try:
                pagina = self._buscar_html_relacionado(ruta_archivo)
            except OSError as error:
                self._escribir_en_consola(
                    f"No se pudo buscar la página web relacionada: {error}\n",
                    "stderr",
                )
                return
            if pagina:
                self._mostrar_preview_archivo(pagina)
            else:
                self._escribir_en_consola(
                    "No se encontró un archivo HTML relacionado en esta carpeta.\n",
                    "warning",
                )
            return

        if extension in (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts"):
            try:
                pagina = self._buscar_html_relacionado(ruta_archivo)
            except OSError as error:
                self._escribir_en_consola(
                    f"No se pudo buscar la página web relacionada: {error}\n",
                    "stderr",
                )
                pagina = None
            if pagina:
                self._mostrar_preview_archivo(pagina)

        ejecutor, lenguaje, error = self._obtener_comando_ejecucion(
            ruta_archivo
        )
        if error:
            self._escribir_en_consola(
                f"{error}\n", "warning"
            )
            return
        comando, argumentos = ejecutor
        directorio = os.path.dirname(ruta_archivo)
        self._escribir_en_consola(
            f"\n>>> Ejecutando {lenguaje}: {os.path.basename(ruta_archivo)}\n"
            f"Directorio de trabajo: {directorio}\n",
            "command",
        )
        self._actualizar_estado_consola(f"Ejecutando {lenguaje}...")
        self.proceso_consola.setWorkingDirectory(directorio)
        self.proceso_consola.start(comando, argumentos)

    def _obtener_comando_ejecucion(self, ruta_archivo):
        extension = os.path.splitext(ruta_archivo)[1].lower()
        if extension == ".py":
            if getattr(sys, "frozen", False):
                interprete_python = find_installed_runtime("python", "python.exe")
                if interprete_python:
                    return (interprete_python, [ruta_archivo]), "Python", None
                lanzador_python = shutil.which("py")
                if lanzador_python:
                    return (
                        lanzador_python,
                        ["-3", ruta_archivo],
                    ), "Python", None
                return (
                    None,
                    None,
                    "No se encontró Python instalado. Instálalo o agrégalo al PATH.",
                )
            return (sys.executable, [ruta_archivo]), "Python", None

        if extension in (".js", ".mjs", ".cjs"):
            ejecutable = find_installed_runtime("node", "node.exe")
            if ejecutable:
                return (ejecutable, [ruta_archivo]), "Node.js", None
            return None, None, "No se encontró Node.js instalado en PATH ni en las ubicaciones habituales."

        if extension in (".ts", ".mts", ".cts"):
            ejecutable = shutil.which("tsx")
            if ejecutable:
                return (ejecutable, [ruta_archivo]), "TypeScript (tsx)", None
            ejecutable = shutil.which("bun")
            if ejecutable:
                return (ejecutable, ["run", ruta_archivo]), "TypeScript (Bun)", None
            ejecutable = shutil.which("deno")
            if ejecutable:
                return (
                    ejecutable,
                    ["run", "--allow-all", ruta_archivo],
                ), "TypeScript (Deno)", None
            ejecutable = find_installed_runtime("node", "node.exe")
            if ejecutable:
                return (
                    ejecutable,
                    ["--experimental-strip-types", ruta_archivo],
                ), "TypeScript (Node.js)", None
            return (
                None,
                None,
                "TypeScript requiere Node.js (con soporte para quitar tipos), "
                "tsx, Bun o Deno.",
            )

        if extension == ".php":
            ejecutable = find_installed_runtime("php", "php.exe")
            if ejecutable:
                return (ejecutable, [ruta_archivo]), "PHP", None
            return None, None, "No se encontró PHP instalado en PATH ni en las ubicaciones habituales."

        if extension == ".rb":
            ejecutable = shutil.which("ruby")
            if ejecutable:
                return (ejecutable, [ruta_archivo]), "Ruby", None
            return None, None, "No se encontró Ruby en el PATH."

        if extension == ".go":
            ejecutable = shutil.which("go")
            if ejecutable:
                return (ejecutable, ["run", ruta_archivo]), "Go", None
            return None, None, "No se encontró Go en el PATH."

        if extension == ".java":
            ejecutable = find_installed_runtime("java", "java.exe")
            if ejecutable:
                return (
                    ejecutable,
                    [ruta_archivo],
                ), "Java (requiere JDK 11 o posterior)", None
            return None, None, "No se encontró Java instalado en PATH ni en las ubicaciones habituales."

        if extension == ".ps1":
            ejecutable = shutil.which("pwsh") or shutil.which("powershell")
            if ejecutable:
                return (
                    ejecutable,
                    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ruta_archivo],
                ), "PowerShell", None
            return None, None, "No se encontró PowerShell en el PATH."

        if extension in (".bat", ".cmd"):
            ejecutable = os.environ.get("COMSPEC") or shutil.which("cmd")
            if ejecutable:
                return (
                    ejecutable,
                    ["/d", "/c", ruta_archivo],
                ), "Windows Batch", None
            return None, None, "No se encontró cmd.exe para ejecutar este archivo."

        if extension in (".sh", ".bash"):
            ejecutable = shutil.which("bash") or shutil.which("sh")
            if ejecutable:
                return (ejecutable, [ruta_archivo]), "Shell", None
            return None, None, "No se encontró bash ni sh en el PATH."

        extensiones_admitidas = (
            ".py, .js, .mjs, .cjs, .ts, .mts, .cts, .php, .rb, "
            ".go, .java, .ps1, .bat, .cmd, .sh y .bash"
        )
        return (
            None,
            None,
            f"Extension '{extension or '(sin extensión)'}' no soportada. "
            f"Formatos admitidos: {extensiones_admitidas}.",
        )

    def manejar_salida_stdout(self):
        if not self.consola_text_edit:
            return
        data = self.proceso_consola.readAllStandardOutput()
        texto = bytes(data).decode("utf-8", errors="replace")
        self._escribir_en_consola(texto, "stdout")
        self._detectar_url_servidor_local(texto)

    def manejar_salida_stderr(self):
        if not self.consola_text_edit:
            return
        data = self.proceso_consola.readAllStandardError()
        texto = bytes(data).decode("utf-8", errors="replace")
        self._escribir_en_consola(texto, "stderr")
        self._detectar_url_servidor_local(texto)

    def terminar_ejecucion_consola(self):
        if self.proceso_consola.state() == QProcess.Running:
            self._consola_interrumpiendo = True
            self._actualizar_estado_consola("Interrumpiendo proceso...")
            self._escribir_en_consola("\nInterrumpiendo proceso...\n", "warning")
            self.proceso_consola.terminate()
            QTimer.singleShot(1500, self._forzar_terminacion_consola)
        if self._shell_consola_activo:
            self._terminar_comando_shell()

    def interrumpir_o_copiar_consola(self):
        if self.consola_text_edit and self.consola_text_edit.textCursor().hasSelection():
            self.consola_text_edit.copy()
        elif self._shell_consola_activo:
            self._terminar_comando_shell()
        elif self.proceso_consola.state() == QProcess.Running:
            self.terminar_ejecucion_consola()
        elif self.consola_text_edit:
            cursor = self.consola_text_edit.textCursor()
            cursor.movePosition(QTextCursor.End)
            self._reemplazar_entrada_consola("")
            cursor = self.consola_text_edit.textCursor()
            cursor.insertText("^C\n")
            self.consola_text_edit.setTextCursor(cursor)
            self._consola_inicio_entrada = cursor.position()
            if self.proceso_shell_consola.state() == QProcess.Running:
                fin_linea = b"\r\n" if sys.platform == "win32" else b"\n"
                self.proceso_shell_consola.write(fin_linea)

    def _terminar_comando_shell(self):
        if self.proceso_shell_consola.state() != QProcess.Running:
            return
        if self.proceso_terminar_shell.state() != QProcess.NotRunning:
            return
        self._shell_consola_interrumpiendo = True
        self._shell_consola_activo = False
        self._actualizar_estado_consola("Interrumpiendo comando...")
        self._escribir_en_consola(
            "\nInterrumpiendo comando de consola...\n", "warning"
        )
        pid = int(self.proceso_shell_consola.processId())
        if sys.platform == "win32":
            self.proceso_terminar_shell.start(
                "taskkill.exe", ["/PID", str(pid), "/T", "/F"]
            )
            return
        try:
            if self._shell_consola_grupo_propio:
                os.killpg(pid, signal.SIGTERM)
            else:
                os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except PermissionError as error:
            self._escribir_en_consola(
                f"No se pudo interrumpir el comando: {error}\n", "stderr"
            )
            return
        QTimer.singleShot(1500, self._forzar_terminacion_shell)

    def _forzar_terminacion_shell(self):
        if (
            self._consola_cerrando
            or self.proceso_shell_consola.state() != QProcess.Running
        ):
            return
        pid = int(self.proceso_shell_consola.processId())
        try:
            if sys.platform == "win32":
                self.proceso_shell_consola.kill()
            elif self._shell_consola_grupo_propio:
                os.killpg(pid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        except PermissionError as error:
            self._escribir_en_consola(
                f"No se pudo terminar el comando: {error}\n", "stderr"
            )

    def terminacion_shell_finalizada(self, exit_code, exit_status):
        if (
            exit_status != QProcess.NormalExit
            or exit_code != 0
        ) and self.proceso_shell_consola.state() == QProcess.Running:
            error = bytes(self.proceso_terminar_shell.readAllStandardError())
            detalle = error.decode("utf-8", errors="replace").strip()
            mensaje = detalle or "Windows no pudo terminar el proceso."
            self._escribir_en_consola(
                f"No se pudo detener el comando: {mensaje}\n", "stderr"
            )
            self.proceso_shell_consola.kill()

    def manejar_error_terminacion_shell(self, error):
        if error == QProcess.FailedToStart:
            self._escribir_en_consola(
                "No se pudo iniciar taskkill para detener el comando.\n",
                "stderr",
            )
            if self.proceso_shell_consola.state() == QProcess.Running:
                self.proceso_shell_consola.kill()

    def _activar_atajo_interrupcion_consola(self):
        if hasattr(self, "atajo_interrumpir_consola"):
            self.atajo_interrumpir_consola.setEnabled(True)

    def _forzar_terminacion_consola(self):
        if (
            self._consola_interrumpiendo
            and self.proceso_consola.state() == QProcess.Running
        ):
            self.proceso_consola.kill()

    def limpiar_consola(self):
        if self.consola_text_edit:
            self.consola_text_edit.clear()
            self._consola_inicio_entrada = 0
            if self._consola_ultimo_prompt and not self._shell_consola_activo:
                self._escribir_en_consola(self._consola_ultimo_prompt, "stdout")

    def _limite_cursor_consola(self):
        return max(0, self.consola_text_edit.document().characterCount() - 1)

    def _cerrar_procesos_consola(self):
        if self._consola_cerrando:
            return
        self._consola_cerrando = True
        self._shell_consola_interrumpiendo = False

        if self.proceso_terminar_shell.state() != QProcess.NotRunning:
            self.proceso_terminar_shell.kill()
            self.proceso_terminar_shell.waitForFinished(500)

        if self.proceso_shell_consola.state() != QProcess.NotRunning:
            pid = int(self.proceso_shell_consola.processId())
            if sys.platform == "win32":
                self.proceso_terminar_shell.start(
                    "taskkill.exe", ["/PID", str(pid), "/T", "/F"]
                )
                self.proceso_terminar_shell.waitForFinished(1500)
                if self.proceso_terminar_shell.state() != QProcess.NotRunning:
                    self.proceso_terminar_shell.kill()
                    self.proceso_terminar_shell.waitForFinished(500)
            else:
                try:
                    if self._shell_consola_grupo_propio:
                        os.killpg(pid, signal.SIGTERM)
                    else:
                        os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    self.proceso_shell_consola.kill()
                self.proceso_shell_consola.waitForFinished(1000)
                if self._shell_consola_grupo_propio:
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except PermissionError:
                        self.proceso_shell_consola.kill()
            if self.proceso_shell_consola.state() != QProcess.NotRunning:
                self.proceso_shell_consola.kill()
                self.proceso_shell_consola.waitForFinished(1000)

        if self.proceso_consola.state() != QProcess.NotRunning:
            self.proceso_consola.terminate()
            if not self.proceso_consola.waitForFinished(500):
                self.proceso_consola.kill()
                self.proceso_consola.waitForFinished(1000)

    def _escribir_en_consola(self, texto, tipo="stdout"):
        if self._consola_cerrando or not self.consola_text_edit or not texto:
            return
        texto = texto.replace("\r\n", "\n").replace("\r", "\n")
        colores = {
            "command": "#569CD6",
            "stdout": "#D4D4D4",
            "stderr": "#F44747",
            "success": "#4EC9B0",
            "warning": "#DCDCAA",
        }
        formato = QTextCharFormat()
        formato.setForeground(QColor(colores.get(tipo, colores["stdout"])))
        cursor_actual = self.consola_text_edit.textCursor()
        limite = self._limite_cursor_consola()
        posicion_actual = min(cursor_actual.position(), limite)
        ancla_actual = min(cursor_actual.anchor(), limite)
        posicion_insercion = min(
            max(0, self._consola_inicio_entrada), limite
        )
        cursor = self.consola_text_edit.textCursor()
        cursor.setPosition(posicion_insercion)
        cursor.insertText(texto, formato)
        nueva_posicion_insercion = cursor.position()
        desplazamiento = nueva_posicion_insercion - posicion_insercion
        self._consola_inicio_entrada = nueva_posicion_insercion
        nuevo_limite = self._limite_cursor_consola()
        cursor = QTextCursor(self.consola_text_edit.document())
        if posicion_actual >= posicion_insercion:
            ancla_nueva = min(ancla_actual + desplazamiento, nuevo_limite)
            posicion_nueva = min(posicion_actual + desplazamiento, nuevo_limite)
            cursor.setPosition(ancla_nueva)
            cursor.setPosition(posicion_nueva, QTextCursor.KeepAnchor)
        else:
            cursor.movePosition(QTextCursor.End)
        self.consola_text_edit.setTextCursor(cursor)
        self.consola_text_edit.ensureCursorVisible()

    def manejar_error_proceso_consola(self, error):
        if hasattr(self, "atajo_interrumpir_consola"):
            self.atajo_interrumpir_consola.setEnabled(False)
        if error == QProcess.FailedToStart:
            self._actualizar_estado_consola("Error al iniciar el proceso")
            self._escribir_en_consola(
                f"No se pudo iniciar el proceso: {self.proceso_consola.errorString()}\n",
                "stderr",
            )

    def proceso_finalizado(self, exitCode, exitStatus):
        if self._consola_cerrando or not self.consola_text_edit:
            return
        if hasattr(self, "atajo_interrumpir_consola"):
            self.atajo_interrumpir_consola.setEnabled(False)
        if self._consola_interrumpiendo:
            self._actualizar_estado_consola("Proceso interrumpido")
            self._escribir_en_consola(
                "\n[proceso interrumpido por el usuario]\n", "warning"
            )
        elif exitCode == 0 and exitStatus == QProcess.NormalExit:
            self._actualizar_estado_consola("Ejecución finalizada correctamente")
            self._escribir_en_consola(
                "\n------- Proceso finalizado exitosamente -------\n", "success"
            )
        else:
            self._actualizar_estado_consola(
                f"Error de ejecución (código {exitCode})"
            )
            self._escribir_en_consola(
                f"\n----- Proceso finalizado con codigo de salida {exitCode} -----\n",
                "stderr",
            )
        self._consola_interrumpiendo = False

if __name__=="__main__":
    app=QApplication(sys.argv)
    try:
        initialize_databases()
        app_gui=ISPIDE()
    except (FileNotFoundError, OSError, RuntimeError) as error:
        QMessageBox.critical(None, "Error al iniciar ISPIDE", str(error))
        sys.exit(1)
    app_gui.window.show()
    sys.exit(app.exec())