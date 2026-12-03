#!/usr/bin/env python3
from flask import Flask, render_template, send_from_directory, request, redirect, url_for, jsonify, make_response
from flask_compress import Compress
import os, json
os.chdir(os.path.dirname(os.path.abspath(__file__)))
from mutagen.mp3 import MP3
from mutagen.flac import FLAC
from mutagen.id3 import ID3, APIC
import lib

app = Flask(__name__)
app.secret_key = "S4Ss0"

Compress(app) # per comprimere le risposte e velocizzare il caricamento, (html, css)

def get_music():
    def album(folder, filename):
        # Recupera il percorso della cartella a partire dal nome logico
        folder_path = MUSIC_FOLDERS.get(folder)
        mp3_path = os.path.join(folder_path, filename)
        
        # Gestione separata per FLAC e MP3, dato che usano tag diversi
        if mp3_path.endswith('.flac'):
            audio = FLAC(mp3_path)
            album = audio.get("ALBUM")
            album_name = album[0] if album else None
        else:
            audio = MP3(mp3_path, ID3=ID3)
            album = audio.get("TALB")  # tag ID3 per il nome album
            album_name = album.text[0] if album else None

        if album_name:
            # Sanifica il nome album da caratteri non validi per i percorsi/filesystem
            album_name = album_name.strip().replace('/', '_').replace('\\', '_').replace('?', 'p')
        else:
            album_name = None

        return album_name

    def track_number(folder, filename):
        # Legge il numero di traccia dal tag, se presente.
        # Ritorna un int oppure None se assente/non valido.
        folder_path = MUSIC_FOLDERS.get(folder)
        mp3_path = os.path.join(folder_path, filename)

        try:
            if mp3_path.endswith('.flac'):
                audio = FLAC(mp3_path)
                raw = audio.get("tracknumber")
                raw_value = raw[0] if raw else None
            else:
                audio = MP3(mp3_path, ID3=ID3)
                raw = audio.get("TRCK")
                raw_value = raw.text[0] if raw else None

            if not raw_value:
                return None

            # Alcuni tag hanno formato "3/12" (traccia/totale): prendo solo la parte prima dello slash
            raw_value = str(raw_value).split('/')[0].strip()
            return int(raw_value)
        except (ValueError, TypeError):
            # Tag mancante, vuoto o non numerico: nessun numero disponibile
            return None

    songs_by_folder = {}
    
    # Cicla su ogni cartella musicale configurata
    for folder_name, folder_path in MUSIC_FOLDERS.items():
        if os.path.exists(folder_path):
            temp_albums = {}
            
            # Filtra solo i file audio supportati (mp3/flac)
            songs = [f for f in os.listdir(folder_path) if f.lower().endswith(('.mp3', '.flac'))]
            songs = sorted(songs, key=lambda x: x.lower())
            
            # Raggruppa i brani per album leggendo i metadati ID3/FLAC
            for filename in songs:
                nome_album = album(folder_name, filename)  # Usa la tua funzione ID3
                if not nome_album:
                    nome_album = "_SCONOSCIUTO_"  # placeholder per brani senza tag album
                
                if nome_album not in temp_albums:
                    temp_albums[nome_album] = []
                temp_albums[nome_album].append(filename)

            # --- LOGICA DI ORDINAMENTO ALBUM ---
            # Prendiamo tutti i nomi degli album trovati
            album_trovati = list(temp_albums.keys())
            
            # Funzione di ordinamento: 
            # 1. Se l'album è in ALBUM_ORDER, usa la sua posizione nella lista.
            # 2. Se non c'è, mettilo dopo (indice alto), mantenendo l'ordine di scoperta.
            # 3. "_SCONOSCIUTO_" va sempre per ultimo.
            def sort_logic(name):
                if name == "_SCONOSCIUTO_":
                    return 9999
                try:
                    return ALBUM_ORDER.index(name)
                except ValueError:
                    # Album non presente in ALBUM_ORDER: lo mette dopo quelli ordinati,
                    # rispettando l'ordine in cui è stato trovato
                    return 8888 + album_trovati.index(name)

            album_ordinati = sorted(album_trovati, key=sort_logic)

            final_structure = {}
            brani_singoli = []

            # Divide gli album "veri" (più tracce) dai brani singoli
            for nome_alb in album_ordinati:
                tracce = temp_albums[nome_alb]
                # Se è un album reale (>1 traccia) e non è lo sconosciuto, lo tiene come album
                if nome_alb != "_SCONOSCIUTO_" and len(tracce) > 1:
                    # --- ORDINAMENTO INTERNO ALL'ALBUM ---
                    # Ordina per numero di traccia (#) se presente; altrimenti va in fondo
                    # e viene ordinato alfabeticamente come fallback.
                    def track_sort_key(fname, _folder=folder_name):
                        num = track_number(_folder, fname)
                        # (0, numero) se il numero c'è -> viene prima; (1, nome) come fallback alfabetico in coda
                        if num is not None:
                            return (0, num, fname.lower())
                        return (1, 0, fname.lower())

                    tracce = sorted(tracce, key=track_sort_key)
                    final_structure[nome_alb] = tracce
                else:
                    # Altrimenti (traccia singola o sconosciuto) finisce tra i brani singoli
                    brani_singoli.extend(tracce)
                    if nome_alb != "_SCONOSCIUTO_":
                        tutti_album_singoli.append(nome_alb)  # traccia gli album "singoli" a parte

            # Brani Singoli: sempre ordinati alfabeticamente
            if brani_singoli:
                final_structure["Brani Singoli"] = sorted(brani_singoli, key=lambda x: x.lower())
            
            songs_by_folder[folder_name] = final_structure
        else:
            # Cartella non esistente: nessun brano da mostrare
            songs_by_folder[folder_name] = {}
            
    return songs_by_folder

# config
DOCKER = os.getenv("DOCKER")
YT_FOLDER = os.getenv("YT_FOLDER", os.path.join("music"))
MUSIC_FOLDER = os.getenv("MUSIC_FOLDER", '')
COVER_FOLDER = os.getenv("COVER_FOLDER", os.path.join("cover"))

MUSIC_FOLDERS, ALBUM_ORDER, ALBUM_FINTI, IP, PORT, YT_FOLDER = lib.load_config(MUSIC_FOLDER, YT_FOLDER, DOCKER)

# variabili globali
googleHome = False
tutti_album_singoli = [] # per tenere traccia di tutti i brani singoli, così da escluderli dagli album in img album

# creazione cartelle se non esistono
os.makedirs(YT_FOLDER, exist_ok=True)
os.makedirs(os.path.join(COVER_FOLDER, "album"), exist_ok=True)

@app.route('/', methods=['GET'])
def index():
    risposta = make_response(render_template('index.html', songs_by_folder=get_music(), pref=load_pref()))
    if request.cookies.get("low-data") == None: # se non cè il cookie
        if (not (request.remote_addr.startswith('192.168.') or request.remote_addr == '127.0.0.1')) or DOCKER:
            risposta.set_cookie('low-data', 'true', max_age=365 * 24 * 60 * 60)
    return risposta

@app.route('/errore', methods=['GET'])
def errore():
    return render_template('404.html', motivo=request.args.get("motivo", "Errore sconosciuto"))

@app.route('/down', methods=['POST'])
def download():
    if nome := lib.down(request.form.get('yt_url'), YT_FOLDER):
        return jsonify({"url": url_for('music', folder="YouTube", filename=nome)}), 200
    else:
        return jsonify({"status": "error"}), 500
    
@app.route('/<folder>/<filename>')
def music(folder, filename):
    if folder_path := MUSIC_FOLDERS.get(folder):
        print("Richiesta file:", folder, filename,  "da", request.remote_addr)
        lowData = request.cookies.get("low-data", False)
        if lowData == "true":
            filename = lib.get_cached_mp3(os.path.join(folder_path, filename))
            return send_from_directory(os.path.dirname(filename), os.path.basename(filename))
        return send_from_directory(folder_path, filename)
    else:
        return "Cartella non trovata", 404

@app.route('/img/<folder>/<filename>', methods=['GET'])
def img(folder, filename):
    folder_path = MUSIC_FOLDERS.get(folder)
    mp3_path = os.path.join(folder_path, filename)
    if mp3_path.endswith('.flac'):
        audio = FLAC(mp3_path)
        album = audio.get("ALBUM")
        album_name = album[0] if album else None
    else:
        audio = MP3(mp3_path, ID3=ID3)
        album = audio.get("TALB")
        album_name = album.text[0] if album else None

    if not tutti_album_singoli: get_music() # per popolare la lista se vuota di tutti gli album singoli, così da escluderli dagli album in img album
    if album_name and album_name not in ALBUM_FINTI and album_name not in tutti_album_singoli:
        album_name = album_name.strip().replace('/', '_').replace('\\', '_').replace('?', 'p')
        img_path = os.path.join(COVER_FOLDER, "album", f"{album_name}.png")
        nome_img = f'{album_name}.png'
        dir_img = os.path.join(COVER_FOLDER, "album")
    else:
        img_path = os.path.join(COVER_FOLDER, f"{filename}.png")
        nome_img = f'{filename}.png'
        dir_img = os.path.join(COVER_FOLDER)

    if not os.path.exists(img_path):
        if mp3_path.endswith('.flac'):
            if audio.pictures:
                for picture in audio.pictures:
                    # Type 3 is usually the Front Cover
                    if picture.type == 3: 
                        try:
                            with open(img_path, "wb") as out_img:
                                out_img.write(picture.data)
                            print(f"Immagine salvata come {img_path}")
                            break 
                        except IOError as e:
                            print(f"Errore: {e}")
        else:
            for tag in audio.tags.values():
                if isinstance(tag, APIC):
                    try:
                        with open(img_path, "wb") as out_img:
                            out_img.write(tag.data)
                            print(f"Immagine salvata come {img_path}")
                    except:
                        pass
                    break
        lib.imgResized(img_path)
    else:
        print("Immagine già presente")
    bad_quality = request.args.get("bad", None)
    if album_name and album_name not in ALBUM_FINTI and album_name not in tutti_album_singoli:
        return redirect("/img/album/" + album_name + ("?bad=true" if bad_quality else ""), code=301) # 301 = permanent ridirect
    else:
        if bad_quality:
            link_bad_quality = lib.imgBadQuality(dir_img, nome_img)
            if link_bad_quality:
                return send_from_directory(*link_bad_quality)
            return "Not found", 404
        return send_from_directory(dir_img, nome_img)

@app.route('/img/album/<album_name>', methods=['GET'])
def img_album(album_name):
    img_path = os.path.join(COVER_FOLDER, "album", f"{album_name}.png")
    if not os.path.exists(img_path):
        # genero l'immagine se non c'è, cosi da avere le immagini pronte nella home
        songs_by_folder = get_music()
        songs = []
        for folder, albums in songs_by_folder.items():
            for alb, tracce in albums.items():
                if alb == album_name:
                    songs = tracce
                    print("Genero immagine per album:", album_name, folder, songs[0])
                    img(folder, songs[0])
                    break
        return "Immagine non trovata", 404
    if request.args.get("bad", None):
        return send_from_directory(*lib.imgBadQuality(os.path.join(COVER_FOLDER, "album"), f"{album_name}.png"))
    return send_from_directory(os.path.join(COVER_FOLDER, "album"), f"{album_name}.png")

@app.route('/google', methods=['POST'])
def google_home_da_sito():
    url = request.form.get('url')
    print("Richiesta di riproduzione su Google Home ricevuta con url:", url)
    if url == 'play':
        lib.playG('play')
    elif url == 'pause':
        lib.playG('pause')
    elif url == 'init':
        global googleHome
        if not googleHome:
            print("Google Home non attivo, inizializzo...")
            if lib.init_google_home():
                googleHome = True
            else:
                return "Google Home non disponibile", 404
        return "Google Home attivo", 1
    elif url == 'stop':
        lib.playG('stop')
        googleHome = False
    elif url.startswith('vol'):
        lib.volG(url[3:])
    else:
        lib.playG('http://'+IP+url)
    return "OK"

# per il webhook di Dialogflow per Google Home actions (non va più, le hanno tolte)
# va con il bot di telegram (+/-)
# non puoi comandarlo dal sito perchè non ciho sbatta di farlo (basta coppiare google_home_da_sito())
@app.route('/google_home', methods=['POST'])
def google_home_da_google():
    data = request.get_json().get('queryResult').get('parameters').get('canz')
    print(data)
    print("Richiesta di riproduzione su Google Home ricevuta")
    global googleHome
    if not googleHome:
        print("Google Home non attivo, inizializzo...")
        if lib.init_google_home():
            googleHome = True
        else:
            return jsonify({"status": "error"}), 2

    solo_tha = get_music().get('Tha Supreme', [])
    canz = lib.getSimileCanz(data, solo_tha)
    url = f"http://{IP}/Tha Supreme/{canz}"
    print("URL da riprodurre:", url)
    lib.playG(url)
    return jsonify({"status": "success"}), 200

@app.route('/sw')
def sw():
    return send_from_directory('static', 'sw.js')

@app.route('/ping', methods=['GET'])
def ping():
    """Endpoint leggero per verificare se il server è raggiungibile dal client.
    Restituisce JSON semplice e può essere richiamato frequentemente dal client.
    """
    return "pong", 200

@app.route('/cerca', methods=['GET'])
def cerca():
    query = request.args.get('q', '')
    if not query:
        return jsonify({"error": "Query mancante"}), 400
    results = lib.search_videos(query, max_results=5)
    return jsonify(results), 200

@app.route('/delete/<folder>/<filename>')
def delete_song(folder, filename):
    folder_path = MUSIC_FOLDERS.get(folder)
    if folder_path:
        file_path = os.path.join(folder_path, filename)
        if os.path.exists(file_path):
            os.remove(file_path)
            pref = load_pref()
            plays = load_plays()
            if f"{filename}" in pref:
                pref.remove(f"{filename}")
                with open('pref.json', 'w') as f:
                    json.dump(pref, f, indent=2)
            # if f"{filename}" in plays:
            #     del plays[f"{filename}"]
            #     with open(PLAYS_FILE, 'w') as f:
            #         json.dump(plays, f, indent=2)
            return "OK", 200
        else:
            return f"ERROR file_path ({file_path})", 500
    else:
        return f"ERROR folder_path ({folder_path})", 500

from datetime import datetime
PLAYS_FILE = os.path.join(os.path.dirname(__file__), 'plays', f'{datetime.now().year}.json')
def load_plays():
    if os.path.exists(PLAYS_FILE):
        with open(PLAYS_FILE, 'r') as f:
            return json.load(f)
    else:
        os.makedirs(os.path.dirname(PLAYS_FILE), exist_ok=True)
        with open(PLAYS_FILE, "w", encoding="utf-8") as f:
            f.write("{}")
    return {}
@app.route('/increment_plays', methods=['POST'])
def increment_plays():
    song = request.form.get('song')
    plays = load_plays()
    if song not in plays:
        plays[song] = [0] * 12  # Initialize a list with 12 elements (one for each month)
    plays[song][datetime.now().month - 1] += 1  # Increment the play count for the current month
    with open(PLAYS_FILE, 'w') as f:
        json.dump(plays, f, indent=2)
    print(f"Incrementato play count per {song}: {plays[song][datetime.now().month - 1]} plays totali")
    return "OK", 200

@app.route('/info', methods=['GET'])
def get_info():
    folder, song = request.args.get('song').split('/')
    plays = load_plays()
    play_count = 0
    for months in plays.values():
        # print(months)
        play_count += sum(months)
    info = lib.get_info(MUSIC_FOLDERS[folder] + '/' + song)
    pref = load_pref()
    return jsonify({'plays': play_count, 'info': info, 'is_pref': song in pref})

@app.route('/stats', methods=['GET'])
def get_stats():
    def load_plays_con_folder():
        def trova_folder(database, canzone):
            for folder, album in database.items():
                # album è un dizionario dove le chiavi sono i titoli e i valori sono liste di canzoni
                for titolo_album, canzoni in album.items():
                    # print(f"Controllo se '{canzone}' in {canzoni}")
                    if canzone in canzoni:
                        return folder
            return None
        bd = get_music()
        plays = load_plays()
        plays_con_folder = {}
        for song, months in plays.items():
                folder = trova_folder(bd, song)
                if folder:
                    plays_con_folder[folder + '/' + song] = sum(months)
        return plays_con_folder
    def hours_played(plays):
        total_seconds = 0.0

        for song, count in plays.items():
            try:
                folder, filename = song.split('/', 1)
                folder_path = MUSIC_FOLDERS.get(folder)
                mp3_path = os.path.join(folder_path, filename)

                if mp3_path.endswith('.flac'):
                    audio = FLAC(mp3_path)
                    duration = audio.info.length
                else:
                    audio = MP3(mp3_path, ID3=ID3)
                    duration = audio.info.length

                total_seconds += duration * count

            except Exception:
                continue

        # Conversione corretta
        total_seconds = int(total_seconds)
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60

        return f"{hours}h {minutes}m"
    plays = load_plays_con_folder()
    total_songs = len(plays)
    total_plays = sum(plays.values())
    total_hours = hours_played(plays)
    classifica = sorted(plays.items(), key=lambda x: x[1], reverse=True)[:10]

    return render_template('stats.html', total_songs=total_songs, total_plays=total_plays, total_hours=total_hours, classifica=classifica)

@app.route('/get_lyrics/<folder>/<filename>')
def get_lyrics(folder, filename):
    if folder_path := MUSIC_FOLDERS.get(folder):
        testo = lib.get_testo(os.path.join(folder_path, filename), DOCKER=DOCKER)
        return (testo, 200) if testo else ("Testo non trovato", 404)
    else:
        return "Cartella non trovata", 404

@app.route('/lyrics')
def lyrics():
    return render_template("lyrics.html")

PREF_FILE = 'pref.json'
def load_pref():
    if os.path.exists(PREF_FILE):
        with open(PREF_FILE, 'r') as f:
            return json.load(f)
    else:
        with open("pref.json", "w", encoding="utf-8") as f:
            f.write("[]")
    return []
@app.route('/pref', methods=['GET', 'POST'])
def pref():
    if request.method == 'GET':
        if song := request.args.get('song'):
            pref = load_pref()
            is_pref = song in pref
            return jsonify({'is_pref': is_pref}), 200
        else:
            return "Skibidi", 400
    song = request.form.get('song')
    pref = load_pref()
    if song in pref:
        pref.remove(song)
        status = "removed"
    else:
        pref.append(song)
        status = "added"
    with open('pref.json', 'w') as f:
        json.dump(pref, f, indent=2)
    return jsonify({"status": status}), 200

@app.route('/chords')
def chords():
    return render_template("chords.html")
@app.route('/get_chords/<filename>')
def get_chords(filename):
    accordi = lib.get_accordi(filename)
    return (accordi, 200) if accordi else ("Accordi non trovati", 404)
@app.route('/chord', methods=['GET', 'POST'])
def get_chord():
    if request.method == 'POST':
        data = request.get_json()
        chords = data.get('chords')
        song = data.get('song')
        lib.salva_accordi(song, chords)
        return "OK", 200
    if chord := request.args.get('chord'):
        return lib.get_accordi(f"singolo{chord}")
    return "Not found", 404

@app.route('/wrapped', methods=['GET'])
def wrapped():
    bd = get_music()
    plays = load_plays()
    dove = {f: folder for folder, albums in bd.items() for tracce in albums.values() for f in tracce}

    brani, artisti, albums_d = [], {}, {}
    artisti_best, artisti_cover = {}, {}  # copertina (folder, file) del brano piu ascoltato per artista
    secondi = 0.0

    for filename, months in plays.items():
        folder = dove.get(filename)
        if not folder:
            continue
        path = os.path.join(MUSIC_FOLDERS[folder], filename)
        try:
            info = lib.get_info(path)
            if "error" in info:
                continue
            durata = (FLAC(path) if path.endswith('.flac') else MP3(path)).info.length
        except Exception:
            continue

        secondi += durata * sum(months)
        brani.append({"folder": folder, "file": filename, "title": info["title"],
                      "artist": info["artist"], "plays": sum(months)})

        # Conta solo l'artista principale (il primo), ignorando gli artisti secondari
        nome = info["artist"].split(", ")[0].strip()
        if nome == "thasup": nome = "tha Supreme"  # correzione per l'artista tha Supreme
        if nome and nome != "Unknown Artist":
            artisti[nome] = artisti.get(nome, 0) + sum(months)
            # Aggiorna la copertina se questo brano e' il piu ascoltato per l'artista
            if sum(months) > artisti_best.get(nome, 0):
                artisti_best[nome] = sum(months)
                artisti_cover[nome] = (folder, filename)

        if info["album"] != "Unknown Album":
            a = albums_d.setdefault(info["album"], {"name": info["album"], "plays": 0, "tracks": 0,
                                                    "folder": folder, "file": filename, "best": 0})
            a["plays"] += sum(months)
            a["tracks"] += 1
            if sum(months) > a["best"]:  # la copertina è quella del brano più ascoltato dell'album
                a["best"], a["folder"], a["file"] = sum(months), folder, filename

    brani.sort(key=lambda s: s["plays"], reverse=True)
    top_artisti = sorted(artisti.items(), key=lambda x: x[1], reverse=True)[:5]
    top_album = sorted((a for a in albums_d.values() if a["tracks"] > 1),  # esclude i singoli
                       key=lambda a: a["plays"], reverse=True)[:3]

    data = {
        "total_songs": len(brani),
        "total_plays": sum(s["plays"] for s in brani),
        "seconds": int(secondi),
        "top_songs": brani[:5],
        "artists": [{"name": n, "plays": p, "folder": artisti_cover.get(n, (None, None))[0], "file": artisti_cover.get(n, (None, None))[1]} for n, p in top_artisti],
        "albums": top_album,
        "loyal": sum(1 for s in brani if s["plays"] >= 50),
        "rare": sum(1 for s in brani if s["plays"] <= 2),
    }
    return render_template('wrapped.html', wrapped=data)

@app.after_request
def add_header(response):
    if request.path.endswith(('.mp3', '.flac')):
        response.headers['Cache-Control'] = 'public, max-age=3600'
    if request.path.startswith('/img/album/'):
        response.headers['Cache-Control'] = 'public, max-age=86400'
    return response

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=PORT)
