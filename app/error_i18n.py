"""Traduzione inglese dei messaggi d'errore del backend.

I messaggi restano scritti in italiano nel codice. Quando la UI è in inglese invia
``X-UI-Lang: en`` e l'handler di :mod:`app.main` traduce ``detail``. Senza header, o per un
messaggio non presente in tabella, la risposta resta quella originale.
Nei modelli ``{nome}`` cattura una parte variabile, a sua volta tradotta se presente.
"""

import re
from typing import Any, Dict, List, Pattern, Tuple

MESSAGES: Dict[str, str] = {
    "LoRA '{id}' disabilitata ({why})": "LoRA '{id}' is disabled ({why})",
    "NSFW disabilitato nelle impostazioni": "NSFW is disabled in the settings",
    "Componente facoltativo non trovato": "Optional component not found",
    "Componente non disponibile su Intel Arc": "Component not available on Intel Arc",
    "Installa prima il motore": "Install the engine first",
    "Aggiorna il motore: serve ComfyUI {v} o successivo": "Update the engine: ComfyUI {v} or later is required",
    "Installazione del nodo non riuscita: {e}": "Node installation failed: {e}",
    # Comuni
    "API Key non valida o mancante": "Invalid or missing API key",
    "Job non trovato": "Job not found",
    "ID job non valido": "Invalid job ID",
    "Timeout attesa completamento job": "Timed out waiting for the job to finish",
    "Nessuno slot specificato": "No slot specified",
    "Slot non valido: {slot}": "Invalid slot: {slot}",
    "File non valido per '{slot}': {msg}": "Invalid file for '{slot}': {msg}",
    "Percorso non esistente": "Path does not exist",
    "Il percorso non è una directory": "The path is not a folder",
    "Percorso non valido": "Invalid path",
    "Documento non disponibile": "Document not available",
    "File non trovato": "File not found",
    "Impossibile aprire la cartella: {target}": "Cannot open the folder: {target}",
    # Riferimenti e media
    "Reference #{n}: dati base64 non validi o immagine corrotta": "Reference #{n}: invalid base64 data or corrupted image",
    "Reference #{n} priva di data, url o local_path": "Reference #{n} has no data, url or local_path",
    "File video non trovato su disco": "Video file not found on disk",
    "ffmpeg non trovato nel sistema": "ffmpeg not found on this system",
    "Estrazione frame fallita": "Frame extraction failed",
    "Frame non valido": "Invalid frame",
    "Frame non trovato": "Frame not found",
    "Video non trovato": "Video not found",
    "Immagine non trovata": "Image not found",
    "kind deve essere 'video' o 'audio'": "kind must be 'video' or 'audio'",
    "Formato {kind} non supportato: {ext}": "Unsupported {kind} format: {ext}",
    "Il video di riferimento deve durare almeno 2 secondi.": "The reference video must be at least 2 seconds long.",
    "Impossibile leggere la durata del video sorgente (file danneggiato o codec non supportato).":
        "Cannot read the source video duration (damaged file or unsupported codec).",
    "Il video sorgente per Character Swap deve durare almeno 3.75 secondi (90 frame a 24 fps).":
        "The Character Swap source video must be at least 3.75 seconds long (90 frames at 24 fps).",
    "Immagini di riferimento non più disponibili": "Reference images are no longer available",
    "File di riferimento non più disponibili": "Reference files are no longer available",
    # Post-processing
    "Post-Processing già accodato o in corso per questo job": "Post-processing is already queued or running for this job",
    "Seleziona almeno un filtro (Upscale o RIFE)": "Select at least one filter (Upscale or RIFE)",
    "Video originale non trovato su disco": "Original video not found on disk",
    "Post-Processing in corso: annullalo prima di eliminarlo": "Post-processing is running: cancel it before deleting it",
    # Video lunghi
    "Nessuna clip salvata per questo job": "No saved clips for this job",
    "Clip non trovata": "Clip not found",
    "Clip inesistente": "Clip does not exist",
    "Solo i video con durata estesa si possono riprendere": "Only extended-duration videos can be resumed",
    "Job ancora in coda o in corso": "The job is still queued or running",
    "Job in coda o in corso": "The job is queued or running",
    "Video già completo: indica from_clip per rigenerare": "Video already complete: set from_clip to regenerate",
    "Le clip di questo video non sono più su disco: usa Riesegui": "The clips of this video are no longer on disk: use Rerun",
    "Indica una durata totale maggiore di zero.": "Enter a total duration greater than zero.",
    "Durata estesa non valida.": "Invalid extended duration.",
    "La sovrapposizione deve essere 17n+5 frame.": "The overlap must be 17n+5 frames.",
    "Clip troppo corte per la sovrapposizione scelta.": "Clips are too short for the selected overlap.",
    "Lunghezza massima delle clip non valida.": "Invalid maximum clip length.",
    "Video sorgente troppo corto.": "Source video too short.",
    "Il motore installato non supporta la continuazione dei video lunghi: aggiorna ComfyUI (0.35 o successivo).":
        "The installed engine does not support long video continuation: update ComfyUI (0.35 or later).",
    "Spazio insufficiente nella cartella output: servono circa {need} GB, liberi {free} GB.":
        "Not enough space in the output folder: about {need} GB needed, {free} GB free.",
    # Generazione
    "Character Swap richiede almeno 1 immagine di riferimento (Persona da sostituire).":
        "Character Swap needs at least 1 reference image (person to insert).",
    "Modalità Character Swap richiede un video sorgente.": "Character Swap mode needs a source video.",
    "Modalità Avatar / Multi-Riferimento richiede da 1 a 9 immagini.": "Avatar / Multi-Reference mode needs 1 to 9 images.",
    "Il profilo selezionato consente max {n} immagini di riferimento (ne hai caricate {m})":
        "The selected profile allows at most {n} reference images (you uploaded {m})",
    "Nessun modello FL2VA trovato su disco (richiesto per modalità FL2VA o Text-to-Video con 0 immagini).":
        "No FL2VA model found on disk (required for FL2VA mode or Text-to-Video with 0 images).",
    # Progetti e libreria
    "ID progetto non valido": "Invalid project ID",
    "Progetto non trovato": "Project not found",
    "Percorso progetto non consentito": "Project path not allowed",
    "Archivio progetto non valido: project.json mancante": "Invalid project archive: project.json is missing",
    "Asset non trovato": "Asset not found",
    "Percorso asset non consentito": "Asset path not allowed",
    "Data URL non valida": "Invalid data URL",
    "Risorsa non trovata": "Resource not found",
    "ID risorsa non valido": "Invalid resource ID",
    "Percorso risorsa non consentito": "Resource path not allowed",
    "Categoria non valida (usa avatars, props o scenes)": "Invalid category (use avatars, props or scenes)",
    "Il nome è obbligatorio": "The name is required",
    "Carica almeno un'immagine": "Upload at least one image",
    # AI
    "Configurazione AI non presente": "AI configuration missing",
    "Nessun provider AI configurato": "No AI provider configured",
    "Nessun modello LLM configurato per questo provider": "No LLM model configured for this provider",
    "AIMODE non attivo nelle impostazioni": "AIMODE is not enabled in the settings",
    "Immagine mancante": "Missing image",
    "Testo vuoto": "Empty text",
    "Connessione LLM fallita: {e}": "LLM connection failed: {e}",
    "Errore AI Vision: {e}": "AI Vision error: {e}",
    "Errore AI Enhance: {e}": "AI Enhance error: {e}",
    "Errore AI Compose: {e}": "AI Compose error: {e}",
    "Errore AI Mermaid: {e}": "AI Mermaid error: {e}",
    "Risposta LLM vuota": "Empty LLM response",
    "Risposta LLM vuota (nessun choice)": "Empty LLM response (no choices)",
    "Risposta LLM troncata (limite di {n} token raggiunto): aumentare il limite o usare un modello con meno ragionamento":
        "LLM response truncated ({n} token limit reached): raise the limit or use a model with less reasoning",
    # Modelli
    "Consentita solo la rimozione di file .incomplete, .part o .tmp": "Only .incomplete, .part or .tmp files can be removed",
    "Percorso fuori dalle cartelle modelli o download": "Path outside the model or download folders",
    "File parziale non trovato": "Partial file not found",
    "Specificare il percorso della cartella da scansionare": "Specify the folder to scan",
    "Cartella non valida o inesistente: {folder}": "Invalid or missing folder: {folder}",
}


def _compile(template: str) -> Pattern[str]:
    parts = re.split(r"\{(\w+)\}", template)
    return re.compile("".join(f"(?P<{p}>.+?)" if i % 2 else re.escape(p) for i, p in enumerate(parts)), re.DOTALL)


_PATTERNS: List[Tuple[Pattern[str], str]] = [(_compile(it), en) for it, en in MESSAGES.items() if "{" in it]


def to_english(text: str) -> str:
    """Traduce un messaggio noto; altrimenti lo restituisce invariato."""
    if text in MESSAGES:
        return MESSAGES[text]
    for pattern, english in _PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            groups = {k: to_english(v) for k, v in match.groupdict().items()}
            return re.sub(r"\{(\w+)\}", lambda m: groups[m.group(1)], english)
    return text


def translate_detail(detail: Any) -> Any:
    """Traduce ``detail`` di HTTPException, stringa o dizionario con ``message``."""
    if isinstance(detail, str):
        return to_english(detail)
    if isinstance(detail, dict) and isinstance(detail.get("message"), str):
        return {**detail, "message": to_english(detail["message"])}
    return detail
