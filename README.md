# ISPIDE

**ISPIDE** es un entorno de desarrollo integrado (IDE) de código abierto diseñado específicamente para el desarrollo web, construido completamente en Python utilizando **PySide6** (Qt6).

## Caracteristicas Principales

* **Asistente visual de construcción de componentes**:
  * **Generación de HTML**: Crea elementos (como botones, formularios, etc.) configurando sus clases, IDs y atributos de forma visual.
  * **Estilizado CSS integrado**: Selector visual de colores (`QColorDialog`) para definir fondo y texto con generación automática de reglas CSS.
  * **Lógica JavaScript por eventos**: Asigna acciones directamente a eventos (como *click*) generando los selectores (`getElementById`) y funciones de forma automática.
  * **Previsualización en tiempo real**: Prueba el componente y su comportamiento (incluyendo alertas y estilos) antes de llevarlo a tu proyecto.
* **Inyección inteligente de código**: Al finalizar la construcción de un componente, el asistente te permite elegir exactamente en qué archivo (`.html`, `.css`, `.js`) y en qué posición insertarlo (al inicio, al final, en la posición del cursor o en una línea específica).
* **Editor de código con pestañas y resaltado de sintaxis**: Soporte para múltiples archivos abiertos simultáneamente con tema oscuro.
* **Vista previa web (`Preview Web`)**: Renderizado en vivo de tus páginas web dentro del mismo entorno gracias a `QtWebEngine`.
* **Explorador de proyectos y consola integrada**: Navegador de archivos lateral, panel de herramientas y consola de salida en una interfaz modular.
* **Sistema de extensiones y base de datos local**: Arquitectura preparada para extensiones y persistencia de datos mediante `SQLite3`.

## Requisitos previos

* **Python 3.8** o superior.
* **PySide6** (incluye `QtWebEngineWidgets`).
* **PyInstaller** *(opcional, solo si deseas compilar el ejecutable `.exe`)*.

## Instalacion y ejecucion desde codigo fuente

1. **Clona este repositorio:**
   ```bash
   git clone https://github.com/Daygamer6034-cmd/ISPIDE
   ```

2. **Ingresa a la carpeta del proyecto:**
   ```bash
   cd ISPIDE
   ```

3. **Instala PySide6:**
   ```bash
   pip install PySide6
   ```

4. **Ejecuta ISPIDE:**
   ```bash
   python main.py
   ```

##  Compilar el ejecutable (.exe) en Windows

El repositorio incluye el script `build-exe.ps1` y el archivo de configuración `ISPIDE.spec` para generar el ejecutable de Windows automáticamente:

1. Asegúrate de tener instalado PyInstaller:
   ```bash
   pip install pyinstaller
   ```
2. Ejecuta el script de compilación desde PowerShell en la raíz del proyecto:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\build-exe.ps1
   ```
   *(O si ya tienes permisos de ejecución de scripts habilitados en tu sistema: `./build-exe.ps1`)*.
3. El ejecutable resultante (`ISPIDE.exe`) se generará dentro de la carpeta `dist/`.

## Instalacion directa

Proximamente se liberara un sitio web donde este el ejecutable (.exe) para su descarga

## Contribuciones

Las contribuciones son bienvenidas. Si quieres aportar nuevas funciones o mejoras:
1. Haz un **Fork** del repositorio.
2. Crea una rama para tu mejora (`git checkout -b feature/mejora`).
3. Haz commit de tus cambios (`git commit -m "Descripción de la mejora"`).
4. Haz push a tu rama (`git push origin feature/mejora`).
5. Abre un **Pull Request**.

## Licencia

Este proyecto está bajo la **Licencia Apache 2.0**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
