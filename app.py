import os, json, tempfile, re
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_session import Session
import fitz  # PyMuPDF
import docx
import openai
import google.generativeai as genai

app = Flask(__name__)
app.secret_key = 'super_secret_key'
app.config['SESSION_TYPE'] = 'filesystem'
Session(app)

USER_FILE = 'users.json'
FEEDBACK_FILE = 'feedback.json'
OPENAI_API_KEY = 'YOUR_OPENAI_API_KEY'
openai.api_key = OPENAI_API_KEY

API_KEYS = [
    "AIzaSyAJ5ysTVKLqAhdxawsfaPGlcYWCUPEmOGI",
    "AIzaSyBp-vHY1gnVsXzQ73Jt6r0e8CZ0K1WWgVY"
]
api_index = 0


def get_gemini_key():
    global api_index
    key = API_KEYS[api_index]
    api_index = (api_index + 1) % len(API_KEYS)
    return key


def generate_gemini(prompt):
    """Generate reply from Gemini with Indian law context and formatting"""
    genai.configure(api_key=get_gemini_key())
    model = genai.GenerativeModel("gemini-2.5-flash")
    prompt = (
        "You are a professional Indian legal AI assistant. "
        "Provide replies strictly based on Indian Constitution, Acts, and case laws. "
        "Use clear, numbered or bulleted points — each point on a new line. "
        "Begin with a one-line summary, then list key legal steps or provisions. "
        "Cite Indian legal sections or acts where applicable (e.g., IPC, CrPC, IT Act, Constitution Articles). "
        "Ensure clarity, conciseness, and easy readability. "
        "Add a short disclaimer at the end stating this is general guidance only.\n\n"
        f"Question: {prompt}"
    )
    response = model.generate_content(prompt).text
    # Replace bullet symbols or stars with newlines for clarity
    response = re.sub(r'[*•-]\s*', '\n• ', response)
    response = re.sub(r'\n{2,}', '\n', response)
    return response.strip()


def load_users():
    if os.path.exists(USER_FILE):
        with open(USER_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_users(users):
    with open(USER_FILE, 'w') as f:
        json.dump(users, f, indent=2)


def load_feedback():
    if os.path.exists(FEEDBACK_FILE):
        with open(FEEDBACK_FILE, 'r') as f:
            return json.load(f)
    return []


def save_feedback(feedback_list):
    with open(FEEDBACK_FILE, 'w') as f:
        json.dump(feedback_list, f, indent=2)


def extract_pdf(uploaded_file):
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
    tmp.write(uploaded_file.read())
    tmp.close()
    text = ''
    try:
        doc = fitz.open(tmp.name)
        for page in doc:
            text += page.get_text('text')
    finally:
        try:
            os.remove(tmp.name)
        except:
            pass
    return text.strip()


# System-level prompt for OpenAI models
system_prompt = (
    "You are a professional Indian Legal AI Assistant. "
    "Always answer based on Indian law, constitution, and legal acts (IPC, CrPC, IT Act, etc). "
    "Use short, numbered or bulleted points with each point on a new line. "
    "Start with a one-line summary, then explain step-by-step remedies or rights under Indian law. "
    "End with a short disclaimer like 'This is general legal information and not a substitute for professional legal advice.'"
)


def keyword_in_message(message, keywords):
    normalized = re.sub(r'[^a-z]', '', message.lower())
    for kw in keywords:
        kw_norm = kw.replace(' ', '')
        if kw_norm in normalized:
            return True
    return False


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/analysis')
def analysis():
    return render_template('analysis.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        users = load_users()
        if username in users and users[username]['password'] == password:
            session['user'] = username
            return redirect(url_for('chat'))
        else:
            return render_template('login.html', error='Invalid credentials')
    return render_template('login.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        users = load_users()
        if username in users:
            return render_template('signup.html', error='User already exists')
        users[username] = {'password': password, 'history': []}
        save_users(users)
        return redirect(url_for('login'))
    return render_template('signup.html')


@app.route('/chat')
def chat():
    if 'user' not in session:
        return redirect(url_for('login'))
    username = session['user']
    users = load_users()
    history = users.get(username, {}).get('history', [])
    history = [msg for msg in history if isinstance(msg, (list, tuple)) and len(msg) == 2]
    return render_template('chat.html', history=history, username=username)


@app.route('/feedback', methods=['GET', 'POST'])
def feedback():
    if 'user' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        fb = {
            "user": session['user'],
            "fullname": request.form.get('fullname'),
            "email": request.form.get('email'),
            "rating": request.form.get('rating'),
            "category": request.form.get('category'),
            "message": request.form.get('feedback'),
        }
        feedback_list = load_feedback()
        feedback_list.append(fb)
        save_feedback(feedback_list)
        return render_template('feedback.html', success="Thanks for your feedback!")
    else:
        return render_template('feedback.html')


@app.route('/review')
def review():
    if 'user' not in session:
        return redirect(url_for('login'))
    feedback_list = load_feedback()
    return render_template('review.html', feedback_list=feedback_list)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/api/upload', methods=['POST'])
def api_upload():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    file = request.files['file']
    filename = file.filename.lower()
    text = ''
    if filename.endswith('.pdf'):
        text = extract_pdf(file)
    elif filename.endswith('.docx'):
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.docx')
        file.save(tmp.name)
        doc = docx.Document(tmp.name)
        text = '\n'.join(p.text for p in doc.paragraphs)
        os.remove(tmp.name)
    elif filename.endswith('.txt'):
        text = file.read().decode('utf-8')
    else:
        return jsonify({'error': 'Unsupported file format'}), 400
    session['last_uploaded_text'] = text
    return jsonify({'text': text})


@app.route('/api/chat', methods=['POST'])
def api_chat():
    data = request.json
    message = data.get('message', '').strip()
    user = session.get('user')
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    # Basic greeting
    greetings = {'hi', 'hello', 'hey'}
    if any(g in message.lower() for g in greetings):
        reply = ("👋 Hello! I'm LegalGuru, your AI Legal Assistant for Indian laws. "
                 "Ask any question related to your rights, cases, or documents — I’ll guide you step by step.")
        users = load_users()
        history = users.get(user, {}).get('history', [])
        history.append(('user', message))
        history.append(('assistant', reply))
        users[user]['history'] = history
        save_users(users)
        return jsonify({'reply': reply})

    users = load_users()
    history = users[user].get('history', [])
    history.append(('user', message))

    messages = [{'role': 'system', 'content': system_prompt}]
    doc_text = session.get('last_uploaded_text')
    doc_keywords = ["document", "summary", "summarise", "summarize", "analyze", "content", "file", "uploaded", "doc"]
    use_doc_text = doc_text and keyword_in_message(message, doc_keywords)

    if use_doc_text:
        prompt = f"{message}\n\nDocument Content:\n{doc_text}"
        messages.append({'role': 'user', 'content': prompt})
    else:
        for role_, msg in history:
            role = 'user' if role_ == 'user' else 'assistant'
            messages.append({'role': role, 'content': msg})

    try:
        completion = openai.ChatCompletion.create(
            model='gpt-4o-mini',
            messages=messages,
            max_tokens=512,
            temperature=0.3
        )
        reply = completion.choices[0].message.content.strip()
    except Exception:
        reply = generate_gemini(messages[-1]['content'])

    # Ensure formatted reply with new lines
    reply = re.sub(r'[*•-]\s*', '\n• ', reply)
    reply = re.sub(r'\n{2,}', '\n', reply).strip()

    history.append(('assistant', reply))
    users[user]['history'] = history
    save_users(users)

    return jsonify({'reply': reply})


if __name__ == '__main__':
    app.run(debug=False, use_reloader=False)
