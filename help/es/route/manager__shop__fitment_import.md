# Importar la compatibilidad desde un archivo
last-checked: 2026-12-31

Suba un archivo CSV para declarar de una sola vez con qué son compatibles muchos productos.

## Cómo funciona
- **Comprobar el archivo**: el archivo se lee y cada fila se asocia a uno de sus productos por el SKU y a los elementos del árbol de compatibilidad. A sus productos no llega nada todavía.
- La comprobación se ejecuta en segundo plano: recargue la página para ver el informe.
- Leer el informe: enumera las filas que el archivo rechazó, las filas que hay que revisar y los productos que la aplicación cambiaría u omitiría.
- **Aplicar el archivo**: solo entonces se escribe la compatibilidad de los productos. Un producto con una fila que hay que revisar se omite por completo.

## Conviene saber
- Sustituir reemplaza la compatibilidad de cada producto del archivo; Añadir conserva la existente y añade las filas nuevas.
- Un archivo grande se aplica en segundo plano: recargue la página para ver el resultado.
- Un archivo solo se puede aplicar una vez.
