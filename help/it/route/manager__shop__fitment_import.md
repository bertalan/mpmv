# Importa la compatibilità da un file
last-checked: 2026-12-31

Carichi un file CSV per dichiarare in una volta sola con che cosa sono compatibili molti prodotti.

## Come funziona
- **Controlla il file**: il file viene letto e ogni riga viene abbinata a uno dei suoi prodotti tramite lo SKU e agli elementi dell'albero di compatibilità. Ai suoi prodotti non arriva ancora nulla.
- Il controllo viene eseguito in background: ricarichi la pagina per vedere il rapporto.
- Legga il rapporto: elenca le righe rifiutate dal file, le righe da rivedere e i prodotti che l'applicazione cambierebbe o salterebbe.
- **Applica il file**: solo allora la compatibilità dei prodotti viene scritta. Un prodotto con una riga da rivedere viene saltato per intero.

## Da sapere
- Sostituire rimpiazza la compatibilità di ogni prodotto del file; aggiungere mantiene quella presente e aggiunge le nuove righe.
- Un file grande viene applicato in background: ricarichi la pagina per vedere il risultato.
- Un file si può applicare una sola volta.
