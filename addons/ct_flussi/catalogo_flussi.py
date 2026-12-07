"""Passi di lavoro per tipo di pratica.

Formato: servizio -> lista di (fase, nome del passo, obbligatorio, giorni per il promemoria, descrizione).
La fase è quella del prodotto (per Saldo e Stralcio la chiave della fase generale della pratica).
Un passo obbligatorio va segnato "Fatto" o "Non applicabile" prima di portare la pratica a una fase successiva.
"giorni" > 0 crea un'attività in agenda quel numero di giorni dopo l'ingresso nella fase.
Esdebitazione: passi e voci ripresi dalla checklist di XAdv.
"""

INGRESSO = [('Nuova', 'Incarico e privacy firmati', True, 0, 'Mandato o incarico firmato e informativa privacy sottoscritta.'),
            ('Nuova', "Documento d'identità acquisito", True, 0, '')]

ESD_XADV = [
    ('1. Primo colloquio e mandato', ['Dati anagrafici', 'Nucleo familiare', 'Consumatore o attività in esercizio (piano del consumatore, concordato minore, esdebitazione dell’incapiente)', 'Meritevolezza', 'Conflitti d’interesse', 'Mandato firmato', 'Privacy firmata']),
    ('2. Identificazione creditori', ['Visura Centrale Rischi Banca d’Italia', 'CRIF / Experian / CTC', 'Estratto di ruolo Agenzia Entrate-Riscossione', 'Cassetto fiscale', 'INPS', 'Tributi locali', 'Finanziarie', 'Privati']),
    ('3. Raccolta documentazione creditori', ['Contratti', 'Piani di ammortamento', 'Estratti conto', 'Decreti ingiuntivi', 'Precetti', 'Pignoramenti', 'Cartelle']),
    ('4. Documentazione reddituale', ['Dichiarazioni dei redditi (ultimi 3 anni)', 'Buste paga o pensione', 'CU', 'ISEE', 'Altri redditi del nucleo']),
    ('5. Ricognizione attivo', ['Visure catastali', 'Visure ipotecarie', 'Veicoli (PRA)', 'Conti correnti', 'Depositi', 'Polizze', 'Partecipazioni', 'Crediti verso terzi']),
    ('6. Ricostruzione passivo', ['Tabella dei debiti per creditore', 'Riconciliazione con le dichiarazioni dei creditori']),
    ('7. Spese di sostentamento', ['Budget familiare mensile', 'Confronto con parametri di legge']),
    ('8. Atti ultimi 5 anni', ['Atti dispositivi', 'Donazioni', 'Protesti', 'Precedenti procedure']),
    ('9. Analisi e scelta procedura', ['Sostenibilità', 'Proposta ai creditori', 'Confronto con alternativa liquidatoria']),
    ('10. Nomina gestore OCC', ['Nomina del gestore', 'Trasmissione del fascicolo', 'Relazione OCC']),
    ('11. Redazione piano/ricorso', ['Redazione del piano', 'Checklist degli allegati', 'Scadenze di deposito']),
]

FLUSSI = {
    'saldo_stralcio': [
        ('nuova', 'Mandato e privacy firmati', True, 0, ''),
        ('nuova', "Documento d'identità acquisito", True, 0, ''),
        ('nuova', 'Delega alla trattativa firmata', True, 0, ''),
        ('raccolta', 'Creditore attuale e società di recupero individuati', True, 0, 'Cessionario, servicer e recuperatore incaricato della posizione.'),
        ('raccolta', 'Saldo del debito verificato', True, 0, 'Estratto o precisazione del credito; se serve, richiesta documentale art. 119 TUB.'),
        ('raccolta', 'Disponibilità economica del cliente verificata', True, 0, 'Somma disponibile e modalità (unica soluzione o rate).'),
        ('proposta', 'Proposta di saldo e stralcio inviata', True, 0, 'Invio tracciato (PEC) e data di invio registrata.'),
        ('proposta', 'Verifica risposta del creditore', False, 15, ''),
        ('trattativa', 'Controproposte registrate nelle note', False, 0, ''),
        ('accordo', 'Accordo scritto del creditore ricevuto', True, 0, ''),
        ('accordo', 'Accordo approvato dal cliente', True, 0, ''),
        ('accordo', 'Scadenza di pagamento inserita', True, 0, ''),
        ('pagamento', 'Pagamento eseguito e quietanza acquisita', True, 0, ''),
        ('pagamento', 'Liberatoria ricevuta', True, 30, 'Sollecitare la liberatoria se non arriva.'),
    ],
    'esdebitazione': [(phase, item, True, 0, '') for phase, items in ESD_XADV for item in items] + [
        ('Depositata', 'Ricorso depositato e data registrata', True, 0, ''),
        ('Depositata', 'Udienza o provvedimento del giudice in agenda', False, 0, ''),
        ('Omologata / Aperta', 'Provvedimento acquisito e comunicato al cliente', True, 0, ''),
        ('In esecuzione', 'Adempimenti periodici del piano verificati', False, 30, ''),
        ('In esecuzione', 'Pagamenti ai creditori verificati', False, 30, ''),
    ],
    'opposizione_di': INGRESSO + [
        ('Analisi decreto e verifica termini', 'Decreto e relata di notifica acquisiti', True, 0, ''),
        ('Analisi decreto e verifica termini', 'Data di notifica inserita (il termine si calcola da solo)', True, 0, 'Termine di 40 giorni dalla notifica, art. 641 c.p.c.: verificare sempre sulla relata.'),
        ('Analisi decreto e verifica termini', 'Provvisoria esecuzione verificata', True, 0, ''),
        ('Raccolta documenti', 'Contratto e documentazione del credito', True, 0, ''),
        ('Raccolta documenti', 'Prove dei pagamenti e contestazioni', False, 0, ''),
        ('Incarico avvocato', 'Avvocato incaricato e procura firmata', True, 0, ''),
        ('Atto di citazione notificato', 'Citazione notificata entro il termine', True, 0, ''),
        ('Iscrizione a ruolo', 'Iscrizione a ruolo eseguita', True, 0, ''),
        ('Mediazione obbligatoria', 'Obbligo di mediazione verificato', True, 0, ''),
        ('Istanza sospensione provvisoria esecuzione', 'Istanza di sospensione depositata', False, 0, ''),
        ('In giudizio', 'Prossima udienza in agenda', False, 0, ''),
        ('Trattativa / transazione', 'Proposta transattiva registrata', False, 0, ''),
    ],
    'opposizione_pign': INGRESSO + [
        ('Analisi atto e verifica termini', 'Atto di pignoramento e precetto acquisiti', True, 0, ''),
        ('Analisi atto e verifica termini', 'Tipo di opposizione individuato e termine inserito', True, 0, 'Il termine dipende dal tipo di opposizione: inserirlo nella scheda dopo la verifica.'),
        ('Raccolta documenti', 'Documentazione del credito e dei pagamenti', True, 0, ''),
        ('Incarico avvocato', 'Avvocato incaricato e procura firmata', True, 0, ''),
        ('Ricorso depositato', 'Ricorso depositato', True, 0, ''),
        ('Istanza di sospensione', 'Istanza di sospensione depositata', False, 0, ''),
        ('Udienza fissata', 'Data di udienza inserita', True, 0, ''),
        ('Conversione / riduzione pignoramento', 'Conversione o riduzione valutata', False, 0, ''),
    ],
    'cartelle': INGRESSO + [
        ('Estratto di ruolo richiesto', 'Estratto di ruolo richiesto', True, 10, 'Verificare la ricezione dell’estratto di ruolo.'),
        ('In analisi', 'Notifiche delle cartelle verificate', True, 0, ''),
        ('In analisi', 'Prescrizione verificata', True, 0, ''),
        ('In analisi', 'Rateizzazione o definizione agevolata valutate', True, 0, ''),
        ('In analisi', 'Intervento scelto e indicato nella scheda', True, 0, ''),
        ('Istanza inviata', 'Istanza o ricorso inviato con ricevuta', True, 0, ''),
        ('In attesa esito', 'Esito sollecitato', False, 30, ''),
    ],
    'cqs_pp': INGRESSO + [
        ('Raccolta documenti', 'Contratto di finanziamento', True, 0, ''),
        ('Raccolta documenti', 'Conteggio estintivo o quietanza di estinzione', False, 0, ''),
        ('Raccolta documenti', 'Piano di ammortamento', False, 0, ''),
        ('In verifica', 'Calcolo del rimborso eseguito', True, 0, ''),
        ('In verifica', 'TAEG e soglia d’usura verificati', True, 0, ''),
        ('Reclamo inviato', 'Reclamo inviato all’intermediario', True, 60, 'Verificare il riscontro al reclamo.'),
        ('Ricorso ABF', 'Ricorso ABF presentato', True, 0, ''),
    ],
    'revolving': INGRESSO + [
        ('Raccolta documenti', 'Contratto della carta', True, 0, ''),
        ('Raccolta documenti', 'Estratti conto', True, 0, ''),
        ('In verifica', 'Verifica usura e TAEG eseguita', True, 0, ''),
        ('Reclamo inviato', 'Reclamo inviato all’intermediario', True, 60, 'Verificare il riscontro al reclamo.'),
        ('Ricorso ABF', 'Ricorso ABF presentato', True, 0, ''),
    ],
    'luce': [
        ('Nuova', 'Privacy firmata', True, 0, ''),
        ('Analisi bolletta', 'Ultima bolletta acquisita', True, 0, ''),
        ('Analisi bolletta', 'POD e consumo annuo inseriti', True, 0, ''),
        ('Offerta proposta', 'Offerta inviata al cliente', True, 7, 'Richiamare il cliente per la risposta.'),
        ('Contratto firmato', "Contratto firmato e documento d'identità", True, 0, ''),
        ('Contratto firmato', 'Verifica attivazione e prima bolletta', False, 45, ''),
    ],
    'gas': [
        ('Nuova', 'Privacy firmata', True, 0, ''),
        ('Analisi bolletta', 'Ultima bolletta acquisita', True, 0, ''),
        ('Analisi bolletta', 'PDR e consumo annuo inseriti', True, 0, ''),
        ('Offerta proposta', 'Offerta inviata al cliente', True, 7, 'Richiamare il cliente per la risposta.'),
        ('Contratto firmato', "Contratto firmato e documento d'identità", True, 0, ''),
        ('Contratto firmato', 'Verifica attivazione e prima bolletta', False, 45, ''),
    ],
    'tutela_legale': INGRESSO + [
        ('In lavorazione', 'Documentazione raccolta', True, 0, ''),
        ('In lavorazione', 'Esito comunicato al cliente', True, 0, ''),
    ],
    'spazio_auto': INGRESSO + [
        ('In lavorazione', 'Documentazione raccolta', True, 0, ''),
        ('In lavorazione', 'Esito comunicato al cliente', True, 0, ''),
    ],
}
