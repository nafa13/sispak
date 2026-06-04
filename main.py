from flask import Flask, render_template, request, jsonify, session
from engine.forward_chain import forward_chaining
from knowledge_base import SYMPTOMS, FRAMES
import re

# Import library NLP & Information Retrieval
from Sastrawi.Stemmer.StemmerFactory import StemmerFactory
from Sastrawi.StopWordRemover.StopWordRemoverFactory import StopWordRemoverFactory
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np
import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()


app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'pakar_sispak_secret')

# Konfigurasi Gemini API
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_GEMINI_API_KEY":
    genai.configure(api_key=GEMINI_API_KEY)

def normalisasi_teks_dengan_api(teks_user):
    # Jika API key belum diubah, kembalikan teks aslinya saja agar sistem tetap jalan tanpa error
    if GEMINI_API_KEY == "YOUR_GEMINI_API_KEY":
        return teks_user
        
    try:
        model = genai.GenerativeModel('gemini-1.5-flash')
        prompt = f"Anda adalah asisten IT ahli. Ubah kalimat abstrak atau bahasa gaul berikut menjadi deskripsi kerusakan laptop yang teknis dan baku. Cukup balas dengan terjemahan teknisnya saja tanpa tambahan kalimat lain. Jika kalimat sama sekali tidak berhubungan dengan komputer, laptop, atau masalah IT, balas dengan 'TIDAK RELEVAN'.\n\nTeks user: '{teks_user}'"
        response = model.generate_content(prompt)
        teks_hasil = response.text.strip()
        
        # Jika AI merasa ini tidak relevan, kembalikan teks aslinya
        if "TIDAK RELEVAN" in teks_hasil.upper():
            return teks_user
            
        print(f"[LLM Normalizer] Input: '{teks_user}' -> Output: '{teks_hasil}'")
        return teks_hasil
    except Exception as e:
        print(f"[LLM Error] {e}")
        return teks_user  # Fallback ke teks asli jika API gagal


def validate_input(input_string, pattern):
    return re.match(pattern, input_string)

@app.route('/')
def index():
    return render_template('index.html')

# @app.route('/forward', methods=['GET', 'POST'])
# def forward():
#     hasil = []
#     gejala_terpilih = []
    
    
    
#     if request.method == 'POST':
#         gejala_terpilih = request.form.getlist('gejala')
        
#         for symptom in gejala_terpilih:
#             if not validate_input(symptom, r'^G\d{2}$'):
#                 return render_template('forward.html', 
#                                        gejala=SYMPTOMS, 
#                                        error="Format kode gejala tidak valid")
        
#         hasil = forward_chaining(gejala_terpilih)

#     return render_template('forward.html', 
#                            gejala=SYMPTOMS, 
#                            hasil=hasil,
#                            gejala_terpilih=gejala_terpilih)




# 1. INISIALISASI SASTRAWI (Stemming & Stopword)
factory_stemmer = StemmerFactory()
stemmer = factory_stemmer.create_stemmer()

factory_stopword = StopWordRemoverFactory()
stopword = factory_stopword.create_stop_word_remover()

# Fungsi untuk melakukan Preprocessing (Tokenization, Stopword, Stemming)
def preprocess_text(text):
    # Case folding (huruf kecil)
    text = text.lower()
    # Stopword Removal (menghapus kata sambung/umum)
    text = stopword.remove(text)
    # Stemming (mengubah ke kata dasar)
    text = stemmer.stem(text)
    return text

# 2. PERSIAPAN DATA KNOWLEDGE BASE (Dijalankan sekali saat server mulai)
# Kita ambil teks dari SYMPTOMS, gabungkan dengan keywords jika ada, lalu di-preprocess
kode_gejala_list = list(SYMPTOMS.keys())
dokumen_gejala = []

for kode in kode_gejala_list:
    teks_asli = SYMPTOMS[kode]['teks']
    # Jika Anda menambahkan 'keywords' di knowledge_base.py, kita gabungkan
    kata_kunci = " ".join(SYMPTOMS[kode].get('keywords', []))
    teks_gabungan = f"{teks_asli} {kata_kunci}"
    
    # Lakukan Preprocessing pada data gejala
    teks_bersih = preprocess_text(teks_gabungan)
    dokumen_gejala.append(teks_bersih)

# Inisialisasi TF-IDF Vectorizer (Sekaligus melakukan Tokenization)
vectorizer = TfidfVectorizer()
# Mengubah dokumen gejala menjadi matriks TF-IDF
tfidf_matrix_gejala = vectorizer.fit_transform(dokumen_gejala)

# 3. FUNGSI INFORMATION RETRIEVAL
def ekstrak_gejala_dengan_ir(teks_user, threshold=0.15):
    # 1. Normalisasi teks user menggunakan LLM (Gemini)
    teks_diterjemahkan = normalisasi_teks_dengan_api(teks_user)
    
    # 2. Preprocessing teks hasil terjemahan API
    teks_user_bersih = preprocess_text(teks_diterjemahkan)
    
    # Jika user hanya ngetik kata yang hilang setelah stopword
    if not teks_user_bersih.strip():
        return []

    # Spell checker / Typo tolerance
    import difflib
    kata_user = teks_user_bersih.split()
    kata_terkoreksi = []
    
    vocab = vectorizer.get_feature_names_out()
    
    for kata in kata_user:
        # Cari kata terdekat di vocabulary (minimal kecocokan 75%)
        matches = difflib.get_close_matches(kata, vocab, n=1, cutoff=0.75)
        if matches:
            kata_terkoreksi.append(matches[0])
        else:
            kata_terkoreksi.append(kata)
            
    teks_user_final = " ".join(kata_terkoreksi)

    # Ubah teks user ke format TF-IDF
    tfidf_user = vectorizer.transform([teks_user_final])
    
    # Hitung Cosine Similarity antara teks user dengan semua gejala di database
    # Hasilnya berupa array persentase kemiripan (contoh: [0.0, 0.8, 0.12, ...])
    similarities = cosine_similarity(tfidf_user, tfidf_matrix_gejala).flatten()
    
    gejala_terdeteksi = []
    # Loop untuk mengecek gejala mana yang miripnya di atas threshold (batas minimal)
    for index, score in enumerate(similarities):
        if score >= threshold: # Jika kemiripan di atas 15%
            gejala_terdeteksi.append(kode_gejala_list[index])
            
    return gejala_terdeteksi


@app.route('/chat')
def chat():
    return render_template('chat.html')

@app.route('/checkbox', methods=['GET', 'POST'])
def checkbox():
    hasil = []
    gejala_terpilih = []
    if request.method == 'POST':
        if request.is_json:
            gejala_terpilih = request.json.get('gejala', [])
        else:
            gejala_terpilih = request.form.getlist('gejala')
            
        for symptom in gejala_terpilih:
            if not validate_input(symptom, r'^G\d{2}$'):
                return render_template('forward.html', 
                                       gejala=SYMPTOMS, 
                                       error="Format kode gejala tidak valid",
                                       terpilih=[])
        hasil = forward_chaining(gejala_terpilih)

    return render_template('forward.html', 
                           gejala=SYMPTOMS, 
                           hasil=hasil,
                           terpilih=gejala_terpilih)

@app.route('/forward', methods=['GET', 'POST'])
def forward():
    hasil = []
    gejala_terpilih = []
    teks_input = ""
    error_msg = None
    
    if request.method == 'POST':
        # Mendukung input baik dari Form-Data (aplikasi web biasa) 
        # maupun dari JSON Body (jika diakses via API / Postman)
        if request.is_json:
            teks_input = request.json.get('gejala_text', '')
        else:
            teks_input = request.form.get('gejala_text', '')
        
        # Ekstrak menggunakan metode Information Retrieval
        gejala_terpilih_baru = ekstrak_gejala_dengan_ir(teks_input, threshold=0.15)
        
        # Stateful memory session
        if 'gejala_history' not in session:
            session['gejala_history'] = []
            
        # Jika ada gejala baru, tambahkan ke history
        if gejala_terpilih_baru:
            for g in gejala_terpilih_baru:
                if g not in session['gejala_history']:
                    session['gejala_history'].append(g)
            session.modified = True
            
        gejala_terpilih = session.get('gejala_history', [])
        
        # Teruskan ke engine sistem pakar
        if len(gejala_terpilih) > 0:
            hasil = forward_chaining(gejala_terpilih)
            
            # Kembalikan JSON dengan status sukses
            return jsonify({
                "status": "success",
                "teks_input": teks_input,
                "gejala_terdeteksi_baru": gejala_terpilih_baru,
                "gejala_terdeteksi_total": gejala_terpilih,
                "hasil_diagnosa": hasil
            }), 200
            
        else:
            error_msg = "Sistem tidak dapat mengenali masalah dari deskripsi Anda. Coba gunakan kata kunci yang lebih spesifik."
            
            # Kembalikan JSON dengan status gagal/error
            return jsonify({
                "status": "error",
                "teks_input": teks_input,
                "gejala_terdeteksi_baru": [],
                "gejala_terdeteksi_total": [],
                "pesan": error_msg
            }), 400

    # Jika method GET
    return jsonify({
        "status": "info",
        "pesan": "Kirimkan POST request dengan parameter 'gejala_text' untuk melakukan diagnosa.",
        "referensi_gejala": SYMPTOMS
    }), 200

@app.route('/clear_session', methods=['POST'])
def clear_session():
    session.pop('gejala_history', None)
    return jsonify({"status": "success", "pesan": "Sesi diagnosa telah direset."})

if __name__ == '__main__':
    app.run(debug=True)