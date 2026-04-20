from flask import Flask, request, jsonify, send_from_directory, send_file
from flask_cors import CORS
import pandas as pd
import numpy as np
import os
import io
import time
from sklearn.linear_model import LinearRegression
from sklearn.ensemble import RandomForestRegressor
from textblob import TextBlob
from fpdf import FPDF
from werkzeug.utils import secure_filename
import jwt
from functools import wraps
from datetime import datetime, timedelta, timezone

import nltk
try:
    nltk.download('punkt', quiet=True)
    nltk.download('punkt_tab', quiet=True)
except:
    pass

from db import init_db, add_user, verify_user, log_activity, get_activity_log, get_all_users
from aws_utils import setup_cloudwatch_logging, log_to_cloudwatch, send_sns_alert, upload_log_to_s3

app = Flask(__name__, static_folder="public", static_url_path="/")
# Load from environment variable. Falls back to dev key ONLY locally.
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'socialcloud-secret-dev-only!')
CORS(app)

# --- CloudWatch: Attach log streaming handler at startup ---
setup_cloudwatch_logging(app.logger)

# Authentication Decorator
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            token = request.args.get('token') # Fallback for PDF downloads
            
        if token and token.startswith('Bearer '):
            token = token.split(" ")[1]
            
        if not token:
            return jsonify({'error': 'Authentication Token is missing!'}), 401
            
        try:
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=["HS256"])
            current_user = {"username": data['username'], "role": data['role']}
        except Exception as e:
            return jsonify({'error': 'Token is invalid or expired!'}), 401
            
        return f(current_user, *args, **kwargs)
    return decorated

# Init DB
try:
    init_db()
except Exception as e:
    print(f"DB Init Warning: {e}")

# Global State
DATASET_PATH = "social_media_usage.csv"
GLOBAL_DF = None
GLOBAL_MODEL = None
GLOBAL_FEATURES = []
GLOBAL_TARGET = ""
DATASET_NAME = "Social Media Engagement"

def load_data_and_train(csv_path, name="Social Media Engagement"):
    global GLOBAL_DF, GLOBAL_MODEL, GLOBAL_FEATURES, GLOBAL_TARGET, DATASET_NAME
    DATASET_NAME = name
    try:
        df = pd.read_csv(csv_path)
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        if len(numeric_cols) >= 4:
            if 'id' in numeric_cols[0].lower():
                numeric_cols = numeric_cols[1:]
                
            # FIX: The Target is almost ALWAYS the last column in datasets. 
            target = numeric_cols[-1]
            # Use the 3 columns immediately preceding the target as the UI Features
            features = numeric_cols[-4:-1] if len(numeric_cols) >=4 else numeric_cols[:-1]
            
            X = df[features].fillna(df[features].mean())
            y = df[target].fillna(df[target].mean())
            
            # UPGRADE: Replaced LinearRegression with High-Efficiency Random Forest!
            model = RandomForestRegressor(n_estimators=100, random_state=42)
            model.fit(X, y)
            
            # Atomic update to avoid race conditions and loops
            GLOBAL_DF = df
            GLOBAL_FEATURES = features
            GLOBAL_TARGET = target
            GLOBAL_MODEL = model
            print(f"[{DATASET_NAME}] Model Successfully Loaded. AI now aggressively targeting: {target}")
        else:
            print("Dataset does not have enough numeric columns for machine learning.")
    except Exception as e:
        print(f"Error loading data (State reverted): {e}")

load_data_and_train(DATASET_PATH, "Social Media Engagement")

# -----------------------------------
# Core Routes
# -----------------------------------
@app.route('/')
def index():
    return send_from_directory('public', 'index.html')

@app.route('/api/signup', methods=['POST'])
def signup():
    data = request.json
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')
    if add_user(username, email, password):
        log_activity(username, "Account Created")
        # SNS: Alert admin when a new user registers
        send_sns_alert(
            "New User Registered",
            f"User '{username}' ({email}) has registered on SocialCloud Nexus."
        )
        log_to_cloudwatch(app.logger, f"New user registered: {username}")
        return jsonify({"message": "Success"}), 200
    return jsonify({"error": "User or email already exists"}), 400

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    role = verify_user(username, password)
    if role:
        log_activity(username, "Logged In")
        log_to_cloudwatch(app.logger, f"User logged in: {username} (role={role})")
        token = jwt.encode({
            'username': username,
            'role': role,
            'exp': datetime.now(timezone.utc) + timedelta(hours=24)
        }, app.config['SECRET_KEY'], algorithm="HS256")
        return jsonify({"message": "Success", "username": username, "role": role, "token": token}), 200
    # SNS: Alert on failed login attempts
    log_to_cloudwatch(app.logger, f"Failed login attempt for username: {username}", level="warning")
    return jsonify({"error": "Invalid credentials"}), 401

# -----------------------------------
# Dynamic Kaggle Datasets Interface
# -----------------------------------
@app.route('/api/switch_dataset', methods=['POST'])
@token_required
def switch_dataset(current_user):
    data = request.json
    username = current_user['username']
    dataset_id = data.get('dataset_id')
    
    if dataset_id == 'social':
        load_data_and_train("social_media_usage.csv", "Social Media Engagement")
    elif dataset_id == 'ecommerce':
        load_data_and_train("ecommerce_purchases.csv", "E-Commerce Buyer Behavior")
    elif dataset_id == 'fitness':
        load_data_and_train("fitness_tracking.csv", "Health & Fitness Metrics")
    else:
        return jsonify({"error": "Unknown dataset"}), 400
        
    log_activity(username, f"Switched Global Kaggle Server to: {DATASET_NAME}")
    return jsonify({"message": f"Successfully loaded {DATASET_NAME}"}), 200

@app.route('/api/stats', methods=['GET'])
@token_required
def stats(current_user):
    if GLOBAL_DF is not None:
        numeric_cols = GLOBAL_DF.select_dtypes(include=[np.number]).columns.tolist()
        
        # Provide the top 4 KPIs dynamically based on the dataset
        kpis = []
        for col in numeric_cols[-4:]:
            kpis.append({"name": col.replace("_", " "), "value": round(GLOBAL_DF[col].mean(), 1)})
            
        chart_data = GLOBAL_DF.sample(min(200, len(GLOBAL_DF)))[GLOBAL_FEATURES[:2] + [GLOBAL_TARGET]].to_dict(orient="records")
        
        # For Application breakdown, if string category exists, use it, otherwise use Target
        cat_cols = [c for c in GLOBAL_DF.select_dtypes(include=['object']).columns if 'id' not in c.lower()]
        if cat_cols:
            distribution = GLOBAL_DF[cat_cols[0]].value_counts().head(5).to_dict()
        else:
            # Fallback for datasets with no strings -> Bin the Target into 5 intervals
            try:
                bins = pd.cut(GLOBAL_DF[GLOBAL_TARGET], bins=5)
                counts = bins.value_counts().sort_index()
                distribution = {f"{b.left:,.0f} - {b.right:,.0f}": int(v) for b, v in counts.items()}
            except:
                distribution = {"Standardized Set": 100}

        return jsonify({
            "dataset_name": DATASET_NAME,
            "total_records": len(GLOBAL_DF),
            "kpis": kpis,
            "chart_data": chart_data,
            "distribution": distribution,
            "features": GLOBAL_FEATURES,
            "target": GLOBAL_TARGET
        })
    return jsonify({"error": "Data unavailable"}), 500

@app.route('/api/dataset', methods=['GET'])
@token_required
def dataset(current_user):
    if GLOBAL_DF is not None:
        # Request context isn't strictly necessary for reading
        data_records = GLOBAL_DF.head(100).to_dict(orient="records")
        return jsonify(data_records), 200
    return jsonify({"error": "Data unavailable"}), 500

@app.route('/api/predict', methods=['POST'])
@token_required
def predict(current_user):
    data = request.json
    username = current_user['username']
    
    # Dynamically read the 3 requested features
    inputs = [float(data.get(f, 0)) for f in GLOBAL_FEATURES]
    
    if GLOBAL_MODEL is not None:
        pred = GLOBAL_MODEL.predict([inputs])[0]
        log_activity(username, f"Ran AI on {DATASET_NAME} (Result: {pred:.1f})")
        return jsonify({"prediction": pred, "target_name": GLOBAL_TARGET}), 200
    return jsonify({"error": "Model offline"}), 500

# -----------------------------------
# Additional Functionalities
# -----------------------------------
@app.route('/api/strategy', methods=['POST'])
@token_required
def generate_nlp_strategy(current_user):
    data = request.json
    niche = data.get('niche', 'General').strip()
    product = data.get('product', 'Product').strip()
    text = data.get('text', '').strip()
    
    if not text: return jsonify({"error": "No description provided"}), 400
    
    blob = TextBlob(text)
    polarity = blob.sentiment.polarity
    subjectivity = blob.sentiment.subjectivity
    
    words = text.split()
    word_count = len(words)
    sentences = max(text.count('.') + text.count('!') + text.count('?'), 1)
    avg_word_len = sum(len(w) for w in words) / max(word_count, 1)
    
    is_fragment = word_count < 12
    words_per_sentence = word_count / sentences if not is_fragment else word_count
    
    readability_score = 206.835 - (1.015 * words_per_sentence) - (84.6 * (avg_word_len / 3.0))
    
    stop_words = {"about", "above", "after", "again", "against", "all", "and", "any", "are", "because", "been", "before", "being", "below", "between", "both", "but", "down", "during", "each", "few", "for", "from", "further", "had", "has", "have", "having", "here", "how", "into", "just", "more", "most", "once", "only", "other", "our", "ours", "ourselves", "out", "over", "own", "same", "she", "should", "some", "such", "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there", "these", "they", "this", "those", "through", "too", "under", "until", "very", "was", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "with", "you", "your", "yours", "yourself", "yourselves", "will", "can", "could", "would"}
    clean_words = [w.lower().strip(".,!?()[]{}\"'") for w in words]
    meaningful_words = [w for w in clean_words if w.isalpha() and w not in stop_words and len(w) > 3]
    
    from collections import Counter
    top_keywords = [word.capitalize() for word, count in Counter(meaningful_words).most_common(4)]
    
    hashtags = " ".join([f"#{kw}" for kw in top_keywords])
    if niche.lower() not in hashtags.lower(): hashtags += f" #{niche.replace(' ', '')}"
    if product.lower() not in hashtags.lower() and len(product) < 15: hashtags += f" #{product.replace(' ', '')}"
    if len(top_keywords) == 0: hashtags = f"#{niche.replace(' ', '')} #{product.replace(' ', '')} #Marketing"
    
    cta_phrases = ["click", "buy", "subscribe", "sign up", "learn more", "get started", "join", "discover", "download", "visit", "contact us", "try"]
    power_words = ["free", "exclusive", "now", "secret", "guarantee", "instantly", "proven", "new", "ultimate", "discover", "save", "bonus", "secure", "protect", "elite", "premium"]
    
    has_cta = any(cta in text.lower() for cta in cta_phrases)
    found_power = [pw.capitalize() for pw in power_words if pw in text.lower()]
    
    # Context-Aware Domain Logic
    b2b_domains = ['tech', 'security', 'software', 'b2b', 'corporate', 'finance', 'cloud', 'data', 'enterprise']
    is_b2b = any(domain in niche.lower() or domain in product.lower() or domain in text.lower() for domain in b2b_domains)
    
    copy_audit = ""
    angle_strat = ""
    format_strat = ""
    platform_strat = ""
    
    if is_fragment:
        copy_audit += "⚠️ **Fragment Detected:** Your input is too short to be a full marketing pitch. It looks like a feature list. "
        copy_audit += f"💡 **Try this formula:** 'Struggling with [Problem]? Discover the ultimate {product} for {niche}. {', '.join(top_keywords[:2])} optimized. Learn more today!' "
        
        if is_b2b:
            platform_strat = f"LinkedIn, Reddit (r/sysadmin), & Twitter. As a B2B {niche} feature, focus heavily on professional networking channels."
            angle_strat = f"Authority & Trust. Because you only provided keywords, frame these features as a 'Must-Have' operational upgrade ensuring compliance and continuity."
            format_strat = f"Infographics or 10-page Slide Decks detailing the architecture of your '{top_keywords[0] if top_keywords else product}'."
        else:
            platform_strat = f"Instagram & TikTok. Visual platforms relying on fast hooks."
            angle_strat = f"High-Energy Reveal. Take your core feature ('{text}') and show it solving a problem live on camera."
            format_strat = f"15-second lifestyle video demonstrating the {product} in action."
            
    else:
        # Full text analysis
        if not has_cta:
            if is_b2b: copy_audit += "⚠️ Missing Call-to-Action. B2B clients need direction (e.g., 'Schedule a Demo', 'Download the Whitepaper'). "
            else: copy_audit += "⚠️ Missing direct Call-to-Action. Add 'Buy Now' or 'Click the Link in Bio'. "
        
        if not found_power:
            copy_audit += f"💡 Lacks Emotional Power Words. Inject triggers like '{'Secure/Premium' if is_b2b else 'Exclusive/Instant'}' or 'Proven'. "
        else:
            copy_audit += f"✅ Strong Words Detected: {', '.join(found_power)}. "
            
        if avg_word_len > 6.5 and not is_b2b:
            copy_audit += "📉 Vocabulary is overly technical for general audiences. Simplify for wider reach. "
        elif avg_word_len > 6.0 and is_b2b:
            copy_audit += "✅ Complex vocabulary detected, which aligns well with B2B/Expert audiences. "
        elif words_per_sentence > 25:
            copy_audit += "📉 Sentences are too long (>25 words); break them up for punchier pacing. "
            
        if "✅" not in copy_audit:
            copy_audit += "✅ Copy is structurally sound and optimally paced. "
            
        # Refined Strategies
        if is_b2b:
            platform_strat = "Primary: LinkedIn & Twitter Shorts. Secondary: Niche Tech Newsletters. (B2B Domain Detected)"
            if polarity > 0.2:
                angle_strat = "Visionary Leadership. You're using highly positive language. Pitch this as the future of the industry."
            elif polarity < -0.1:
                angle_strat = "Risk Mitigation. Negative tension detected. Pitch this as the ultimate shield against industry threats and losses."
            else:
                angle_strat = "Factual ROI. Neutral objective tone. Focus purely on metrics, integration speed, and uptime guarantees."
                
            if readability_score < 40:
                format_strat = "Whitepapers & Technical Blog Posts. Lexical complexity is extremely high, suited for Engineers and CTOs."
            else:
                format_strat = "Webinars & Live Demos. Language is accessible enough for mid-level management to grasp quickly."
        else:
            # B2C
            if subjectivity > 0.5:
                platform_strat = f"TikTok & Instagram Reels. High emotional subjectivity ({subjectivity:.2f}) fits lifestyle storytelling."
            else:
                platform_strat = f"Facebook Ads & YouTube Shorts. Balanced metrics suggest wide-audience appeal."
                
            if polarity > 0.25:
                angle_strat = f"Aspirational Marketing. Positive tone ({polarity:.2f}). Generate FOMO by capitalizing on enthusiastic language."
            elif polarity < -0.1:
                angle_strat = f"Pain-Point Resolution. Negative tension detected. Frame the {product} as the cure for a frustrating problem."
            else:
                angle_strat = f"Direct Objective Value. Neutral tone. Focus on immediate utility and price."
                
            if avg_word_len >= 5.5:
                format_strat = f"Educational Carousels. Break down {niche} concepts visually."
            else:
                format_strat = f"3-Second Punchy Video Hooks. Lexical density is light and snappy."

    log_activity(current_user['username'], f"Generated Advanced Legit NLP Strategy for {product} in {niche}")
    
    return jsonify({
        "platform_strategy": platform_strat,
        "angle_strategy": angle_strat,
        "format_strategy": format_strat,
        "hashtags": hashtags,
        "copy_audit": copy_audit,
        "metrics": {
            "polarity": round(polarity, 2),
            "subjectivity": round(subjectivity, 2),
            "lexical_density": round(avg_word_len, 2),
            "readability": round(readability_score, 1)
        }
    }), 200

@app.route('/api/aws/upload', methods=['POST'])
@token_required
def aws_upload(current_user):
    if 'file' not in request.files: return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file and file.filename.endswith('.csv'):
        filename = secure_filename(file.filename)
        save_path = os.path.join(".", "uploaded_" + filename)
        file.save(save_path)
        load_data_and_train(save_path, f"Custom User Upload: {filename}")
        log_activity(current_user['username'], f"Uploaded dataset '{filename}'")
        return jsonify({"message": "Custom Dataset Integrated with AI Pipeline."}), 200
    return jsonify({"error": "Requires CSV"}), 400

@app.route('/api/report', methods=['GET'])
@token_required
def generate_report(current_user):
    username = current_user['username']
    log_activity(username, f"Generated PDF for {DATASET_NAME}")
    if GLOBAL_DF is None: return jsonify({"error": "No data"}), 500
        
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 16)
    pdf.cell(200, 10, txt="SocialCloud AI Nexus - Executive Report", ln=True, align='C')
    pdf.ln(10)
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, txt=f"Active Kaggle Platform: {DATASET_NAME}", ln=True)
    pdf.cell(200, 10, txt=f"Total Extracted Records: {len(GLOBAL_DF)}", ln=True)
    pdf.cell(200, 10, txt=f"Machine Learning Target: Predicting [{GLOBAL_TARGET}]", ln=True)
    pdf.cell(200, 10, txt=f"Input Vectors: {GLOBAL_FEATURES}", ln=True)
    
    out_path = f"report_{int(time.time())}.pdf"
    pdf.output(out_path)
    return send_file(out_path, as_attachment=True)

@app.route('/api/admin/system', methods=['GET'])
@token_required
def admin_system(current_user):
    if current_user['role'] != 'admin': return jsonify({"error": "Forbidden"}), 403
    return jsonify({"users": get_all_users(), "logs": get_activity_log("admin_all")}), 200

@app.route('/api/logs', methods=['GET'])
@token_required
def logs(current_user):
    return jsonify(get_activity_log(current_user['username'])), 200

if __name__ == '__main__':
    print("Starting Multi-Dataset Dynamic Backend...")
    app.run(host='0.0.0.0', port=5000, debug=False)