import os
import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, session, flash
from datetime import datetime
import hashlib

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-ubah-di-produksi')

# Konfigurasi database dari environment variables
db_config = {
    'host': os.environ.get('DB_HOST'),
    'user': os.environ.get('DB_USER'),
    'password': os.environ.get('DB_PASSWORD'),
    'database': os.environ.get('DB_NAME'),
    'port': int(os.environ.get('DB_PORT', 3306)),
    'ssl_ca': 'ca.pem',  # Pastikan file ca.pem ada di root proyek
    'use_pure': True
}

def get_db_connection():
    return mysql.connector.connect(**db_config)

# ==================== ROUTE MAHASISWA ====================

@app.route('/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        nim = request.form['nim'].strip()
        nama = request.form['nama'].strip()
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Cek apakah user sudah ada
        cursor.execute("SELECT id, nama FROM users WHERE nim = %s", (nim,))
        user = cursor.fetchone()
        
        if user:
            # Login
            session['user_id'] = user[0]
            session['nama'] = user[1]
            session['nim'] = nim
            session['role'] = 'mahasiswa'
        else:
            # Auto-registrasi
            cursor.execute("INSERT INTO users (nim, nama) VALUES (%s, %s)", (nim, nama))
            conn.commit()
            user_id = cursor.lastrowid
            session['user_id'] = user_id
            session['nama'] = nama
            session['nim'] = nim
            session['role'] = 'mahasiswa'
        
        cursor.close()
        conn.close()
        return redirect(url_for('dashboard'))
    
    return render_template('login.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Ambil semua kuis beserta status pengerjaan
    cursor.execute("""
        SELECT q.*, 
               g.nilai_total, g.komentar, g.waktu_submit,
               CASE WHEN g.id IS NOT NULL THEN 'Sudah' ELSE 'Belum' END AS status
        FROM quizzes q
        LEFT JOIN grades g ON q.id = g.quiz_id AND g.user_id = %s
        ORDER BY q.deadline ASC
    """, (user_id,))
    quizzes = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('kuis.html', quizzes=quizzes, nama=session['nama'])

@app.route('/kuis/<int:quiz_id>')
def kerjakan_kuis(quiz_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Cek apakah sudah pernah dikerjakan
    cursor.execute("SELECT id FROM grades WHERE user_id = %s AND quiz_id = %s", (user_id, quiz_id))
    if cursor.fetchone():
        flash('Anda sudah mengerjakan kuis ini!', 'warning')
        return redirect(url_for('dashboard'))
    
    # Ambil soal-soal
    cursor.execute("SELECT * FROM questions WHERE quiz_id = %s", (quiz_id,))
    questions = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    if not questions:
        flash('Kuis belum memiliki soal.', 'danger')
        return redirect(url_for('dashboard'))
    
    return render_template('soal.html', questions=questions, quiz_id=quiz_id)

@app.route('/submit_kuis', methods=['POST'])
def submit_kuis():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    quiz_id = request.form['quiz_id']
    jawaban = request.form.to_dict()
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Ambil semua soal
    cursor.execute("SELECT id, jawaban_benar FROM questions WHERE quiz_id = %s", (quiz_id,))
    questions = cursor.fetchall()
    
    benar = 0
    total = len(questions)
    
    for q in questions:
        user_answer = jawaban.get(f'q_{q["id"]}')
        if user_answer == q['jawaban_benar']:
            benar += 1
    
    nilai = round((benar / total) * 100, 2) if total > 0 else 0
    
    # Simpan nilai
    cursor.execute("""
        INSERT INTO grades (user_id, quiz_id, nilai_total, waktu_submit)
        VALUES (%s, %s, %s, NOW())
    """, (user_id, quiz_id, nilai))
    conn.commit()
    
    cursor.close()
    conn.close()
    
    flash(f'Nilai Anda: {nilai}%', 'success')
    return redirect(url_for('dashboard'))

# ==================== ROUTE ADMIN ====================

@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username == 'admin' and password == 'admin123':
            session['role'] = 'admin'
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Username atau password salah!', 'danger')
    return render_template('admin_login.html')

@app.route('/admin')
def admin_dashboard():
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Ambil semua kuis
    cursor.execute("SELECT * FROM quizzes ORDER BY deadline DESC")
    quizzes = cursor.fetchall()
    
    # Ambil semua nilai mahasiswa
    cursor.execute("""
        SELECT u.nama, u.nim, q.judul, g.nilai_total, g.komentar, g.waktu_submit, g.quiz_id, g.user_id
        FROM grades g
        JOIN users u ON g.user_id = u.id
        JOIN quizzes q ON g.quiz_id = q.id
        ORDER BY g.waktu_submit DESC
    """)
    grades = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('admin.html', quizzes=quizzes, grades=grades)

@app.route('/admin/buat_kuis', methods=['POST'])
def buat_kuis():
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    judul = request.form['judul']
    deadline = request.form['deadline']
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO quizzes (judul, deadline) VALUES (%s, %s)", (judul, deadline))
    conn.commit()
    quiz_id = cursor.lastrowid
    cursor.close()
    conn.close()
    
    flash(f'Kuis "{judul}" berhasil dibuat!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/hapus_kuis/<int:quiz_id>', methods=['POST'])
def hapus_kuis(quiz_id):
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM quizzes WHERE id = %s", (quiz_id,))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Kuis berhasil dihapus!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/tambah_soal', methods=['POST'])
def tambah_soal():
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    quiz_id = request.form['quiz_id']
    pertanyaan = request.form['pertanyaan']
    opsi_a = request.form['opsi_a']
    opsi_b = request.form['opsi_b']
    opsi_c = request.form['opsi_c']
    opsi_d = request.form['opsi_d']
    jawaban_benar = request.form['jawaban_benar']
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO questions (quiz_id, pertanyaan, opsi_a, opsi_b, opsi_c, opsi_d, jawaban_benar)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (quiz_id, pertanyaan, opsi_a, opsi_b, opsi_c, opsi_d, jawaban_benar))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Soal berhasil ditambahkan!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/hapus_soal/<int:soal_id>', methods=['POST'])
def hapus_soal(soal_id):
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM questions WHERE id = %s", (soal_id,))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Soal berhasil dihapus!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/komentar/<int:user_id>/<int:quiz_id>', methods=['POST'])
def beri_komentar(user_id, quiz_id):
    if session.get('role') != 'admin':
        return redirect(url_for('admin_login'))
    
    komentar = request.form['komentar']
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE grades SET komentar = %s WHERE user_id = %s AND quiz_id = %s", 
                   (komentar, user_id, quiz_id))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Komentar berhasil dikirim!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)