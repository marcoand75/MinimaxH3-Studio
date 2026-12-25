"""Traduzione inglese dei messaggi d'errore del backend.

I messaggi restano scritti in italiano nel codice. Quando la UI è in inglese invia
``X-UI-Lang: en`` e l'handler di :mod:`app.main` traduce ``detail``. Senza header, o per un
messaggio non presente in tabella, la risposta resta quella originale. Errori e avvisi salvati nei job
li traduce la UI con la stessa tabella (``GET /api/v1/i18n/messages``).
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
    "Indica una durata maggiore di zero.": "Enter a duration greater than zero.",
    "Scena {n}: indica una durata maggiore di zero.": "Scene {n}: enter a duration greater than zero.",
    "Il video sorgente è già stato usato tutto: non c'è altro movimento da seguire.":
        "The source video has already been used to the end: there is no more motion to follow.",
    "Il latente dell'ultima clip non è più su disco: rigenerala prima di prolungare":
        "The latent of the last clip is no longer on disk: regenerate it before extending",
    "Nodi per i video lunghi non caricati dal motore ({nodes}): riavvia il motore dalle Impostazioni.":
        "Long video nodes not loaded by the engine ({nodes}): restart the engine from Settings.",
    "Manca il latente della clip {k}: rigenerala prima di continuare": "The latent of clip {k} is missing: regenerate it before continuing",
    "Clip {k}: il grafo produce {got} frame invece di {want}": "Clip {k}: the graph produces {got} frames instead of {want}",
    "Clip {k}: latente non salvato": "Clip {k}: latent not saved",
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
    "Modello UNet GGUF '{name}' non supportato con city96/ComfyUI-GGUF: usare un checkpoint safetensors (pruned_int8_convrot / w6a8) oppure migrare a molbal/ComfyUI-GGUF.":
        "GGUF UNet model '{name}' is not supported with city96/ComfyUI-GGUF: use a safetensors checkpoint (pruned_int8_convrot / w6a8) or move to molbal/ComfyUI-GGUF.",
    "Nessun file video restituito dal nodo SaveVideo ({node})": "No video file returned by the SaveVideo node ({node})",
    "Componenti facoltativi non caricati dal motore ({nodes}): riavvia il motore dalle Impostazioni.":
        "Optional components not loaded by the engine ({nodes}): restart the engine from Settings.",
    "Errore ComfyUI su nodo {node}: {msg}": "ComfyUI error on node {node}: {msg}",
    "Esecuzione interrotta su ComfyUI (execution_interrupted)": "Execution interrupted in ComfyUI (execution_interrupted)",
    "Runtime Python non trovato in {path}. Eseguire {script}.": "Python runtime not found in {path}. Run {script}.",
    "Backend Intel Arc selezionato ma componenti non installati: eseguire 'python -m app.bootstrap_engine --gpu xpu' con l'app chiusa.":
        "Intel Arc backend selected but its components are not installed: run 'python -m app.bootstrap_engine --gpu xpu' with the app closed.",
    "Motore terminato prematuramente (exit={code})": "The engine stopped too early (exit={code})",
    "[H3 Studio] Errore CUDA o integrità tensori rilevato: il motore viene riavviato automaticamente per ripristinare uno stato VRAM pulito.":
        "[H3 Studio] CUDA or tensor integrity error detected: the engine is restarted automatically to restore a clean VRAM state.",
    "[H3 Integrity Guard] {label} contiene valori non finiti: file NON salvato.":
        "[H3 Integrity Guard] {label} contains non-finite values: file NOT saved.",
    "Video originale del Pass 1 non trovato su disco": "Original Pass 1 video not found on disk",
    "Verifica file post-download fallita: {e}": "File check after download failed: {e}",
    "SHA-256 non valido: {got} != {want}": "Invalid SHA-256: {got} != {want}",
    "Motore Mini-ComfyUI non trovato in {path}": "Mini-ComfyUI engine not found in {path}",
    "Post-Processing annullato": "Post-processing cancelled",
    # Avvisi del grafo
    "Turbo LoRA disattivata: il modello selezionato usa una build diversa (NF4/full) e le LoRA dist non sono compatibili.":
        "Turbo LoRA disabled: the selected model uses a different build (NF4/full) and the distilled LoRAs are not compatible.",
    "Intel Arc: Character Swap usa il modello INT8 al posto del GGUF.": "Intel Arc: Character Swap uses the INT8 model instead of the GGUF one.",
    "Intel Arc: ottimizzazioni H3 per NVIDIA disattivate.": "Intel Arc: H3 optimizations for NVIDIA are disabled.",
    "short_edge {v} non valido per Viggle Remake (480–736 a passi di 32): usato {used}.":
        "short_edge {v} is not valid for Viggle Remake (480–736 in steps of 32): {used} used.",
    "Pins '{pins}' non numerici: ancoraggio disattivato.": "Pins '{pins}' are not numbers: anchoring disabled.",
    "Pins '{pins}' fuori dall'intervallo [0, {n}): ancoraggio disattivato.": "Pins '{pins}' outside the range [0, {n}): anchoring disabled.",
    "Pins '{pins}': Viggle Remake richiede un pin per ciascuna delle {n} immagini (oppure nessuno): ancoraggio disattivato, le immagini restano reference.":
        "Pins '{pins}': Viggle Remake needs one pin for each of the {n} images (or none): anchoring disabled, the images stay as references.",
    "Preset 'cinema' (28 step) su tier {tier}: tempi di generazione molto elevati.": "Preset 'cinema' (28 steps) on tier {tier}: very long generation times.",
    "Profilo modello '{p}' deprecato/sconosciuto: usato 'standard'.": "Model profile '{p}' is deprecated or unknown: 'standard' used.",
    "FL2VA non presente per profilo '{p}': fallback esplicito su '{name}'.": "FL2VA not available for profile '{p}': '{name}' used instead.",
    "Nessun modello FL2VA su disco: mantenuta architettura Ref2VA.": "No FL2VA model on disk: Ref2VA architecture kept.",
    "Text Encoder INT4 ConvRot non trovato su disco: fallback su NVFP4.": "INT4 ConvRot text encoder not found on disk: NVFP4 used instead.",
    "Text Encoder GGUF '{name}' noto come incompatibile con llama.cpp in ComfyUI.": "GGUF text encoder '{name}' is known to be incompatible with llama.cpp in ComfyUI.",
    "AnyFlow 2.0 non utilizzabile ({why}): usata la Turbo LoRA a 4 step.": "AnyFlow 2.0 cannot be used ({why}): 4-step Turbo LoRA used.",
    "non presente nel catalogo": "not in the catalog",
    "non provato su Intel Arc": "not tested on Intel Arc",
    "nodo '{node}' mancante": "node '{node}' missing",
    "serve ComfyUI {v} o successivo": "ComfyUI {v} or later is required",
    "file del modello non trovato su disco": "model file not found on disk",
    "modello NF4": "NF4 model",
    "non supportata": "not supported",
    "AnyFlow 2.0 per FL2VA è addestrato solo da testo: con immagini di inizio o fine il risultato può variare.":
        "AnyFlow 2.0 for FL2VA was trained on text only: with start or end images the result may vary.",
    "Turbo LoRA disattivata su build NF4: impostati {n} step (res_multistep/simple).": "Turbo LoRA disabled on the NF4 build: {n} steps set (res_multistep/simple).",
    "Turbo LoRA disattivata su build NF4.": "Turbo LoRA disabled on the NF4 build.",
    "Turbo LoRA non trovata su disco: eseguito fallback sicuro a {n} step (res_multistep/simple).":
        "Turbo LoRA not found on disk: fell back safely to {n} steps (res_multistep/simple).",
    "LoRA '{id}' scartata per conflitto con un'altra LoRA selezionata.": "LoRA '{id}' skipped: conflicts with another selected LoRA.",
    "LoRA '{id}' non presente nel catalogo.": "LoRA '{id}' is not in the catalog.",
    "LoRA '{id}' disabilitata ({why}).": "LoRA '{id}' is disabled ({why}).",
    "LoRA '{id}' scartata: NSFW disabilitato.": "LoRA '{id}' skipped: NSFW disabled.",
    "LoRA '{id}' scartata: incompatibile con architettura '{arch}'.": "LoRA '{id}' skipped: not compatible with the '{arch}' architecture.",
    "LoRA '{id}' scartata: nodo '{node}' mancante.": "LoRA '{id}' skipped: node '{node}' missing.",
    "LoRA '{id}' scartata: file non trovato su disco.": "LoRA '{id}' skipped: file not found on disk.",
    "Attive {n} Enhancer LoRA contemporanee: possibile degrado qualità{suffix}.": "{n} Enhancer LoRAs active together: quality may drop{suffix}.",
    " con Turbo": " with Turbo",
    "Attive {n} Enhancer LoRA contemporanee: possibile degrado qualità.": "{n} Enhancer LoRAs active together: quality may drop.",
    "LoRA 'avatar_realism' attiva (trigger 'r34l1sm' iniettato): in scene con dialogo H3 può pronunciarlo ad alta voce.":
        "LoRA 'avatar_realism' active (trigger 'r34l1sm' injected): in scenes with dialogue H3 may say it out loud.",
    "LoRA '{id}': nodo '{node}' mancante, caricata con fallback LoraLoaderModelOnly (senza isolamento audio).":
        "LoRA '{id}': node '{node}' missing, loaded with LoraLoaderModelOnly instead (no audio isolation).",
    "Durata ridotta da {a}s a {b}s per limite max {n} frame ({tier}).": "Duration reduced from {a}s to {b}s: limit of {n} frames ({tier}).",
    "H3ModalityLoraLoader attiva: qkv_streaming_mode='Off' e mlp_memory='off' impostati su H3MemoryOptimization per evitare il bypass dei wrapper LoRA.":
        "H3ModalityLoraLoader active: qkv_streaming_mode='Off' and mlp_memory='off' set on H3MemoryOptimization so the LoRA wrappers are not bypassed.",
    "Anteprima KJ disabilitata: 'taeh3.safetensors' non trovato in vae_approx.": "KJ preview disabled: 'taeh3.safetensors' not found in vae_approx.",
    "Modalità FL2VA supporta max 2 immagini (first/last frame): le altre sono state ignorate.":
        "FL2VA mode supports at most 2 images (first/last frame): the others were ignored.",
    "M1 primo+ultimo fotogramma richiede 2 immagini: keyframe ignorato.": "M1 first+last frame needs 2 images: keyframe ignored.",
    # Nodi inclusi (arrivano dentro l'errore di ComfyUI)
    "Serve un latente video+audio di MiniMax H3": "A MiniMax H3 video+audio latent is required",
    "Risoluzione diversa fra le clip della catena": "The clips of the chain have different resolutions",
    "Latente della catena non valido: {path}": "Invalid chain latent: {path}",
    "Latente {path}: durata diversa da quella pianificata": "Latent {path}: duration different from the plan",
    "Clip {k}: decodificati {got} frame su {want}": "Clip {k}: {got} frames decoded out of {want}",
    "Pass 2: prodotti {got} fotogrammi, attesi almeno {want}": "Pass 2: {got} frames produced, at least {want} expected",
    "I pezzi del Pass 2 hanno formati diversi": "The Pass 2 parts have different formats",
    "H3AnyFlowBridge va collegato dopo il nodo AnyFlow 2.0 LoRA": "H3AnyFlowBridge must be connected after the AnyFlow 2.0 LoRA node",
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
    "Errore AI Scene: {e}": "AI Scenes error: {e}",
    "Il modello non ha restituito scene valide: riprova o usa un modello più capace":
        "The model returned no valid scenes: try again or use a more capable model",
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
