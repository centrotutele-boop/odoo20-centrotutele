# Odoo 20 — Centro Tutele

Moduli Odoo per anagrafiche, pratiche, team e agenda di Centro Tutele. Installa **Operatività Centro Tutele** (`ct_operativo`): Odoo installerà le relative dipendenze.

## Installazione su un database di prova

1. Usa Odoo 20 e PostgreSQL. Il collaudo ha usato Odoo `20.0-20261203`.
2. Aggiungi la directory `addons/` di questo repository all'`addons_path` senza rimuovere i percorsi standard. Assicurati che l'interprete di Odoo disponga di `phonenumbers` e `python-stdnum`.
3. Riavvia Odoo e aggiorna l'elenco delle App; rimuovi il filtro App se non vedi `ct_operativo`. Installa `ct_operativo` su un database vuoto. Prima di operare su un database esistente, verifica un backup di database e filestore.
4. Assegna ruoli e team. Configura la corrispondenza solo se necessaria e usa credenziali locali separate; il repository non ne contiene. Non esporre direttamente Odoo su Internet.

## Collaudo Saldo e Stralcio

`qa/saldo_e_stralcio.py` si esegue inviandolo a stdin di `odoo-bin shell -c <config-test> -d <db-test> --no-http`, su un database **isolato e sacrificabile** il cui nome inizia per `ct_test_`, con il modulo installato e senza server di posta attivi. Crea dati fittizi via form Odoo lato server, verifica anagrafica, pratica, calcoli, agenda e fascicolo. Non è un test del browser o dell'invio email/PEC. Non contiene né comprova il flusso di firma privacy.

## Contenuto

Snapshot dei moduli installati che fanno parte delle dipendenze di `ct_operativo`, non una copia dell'istanza. Non include backup, filestore, configurazioni, log, allegati o importazioni XAdv. I manifest indicano la licenza dei singoli moduli; il dataset dei comuni ha [attribuzione separata](addons/ct_contatti/ATTRIBUZIONE.md).
