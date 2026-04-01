from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
from functools import wraps
import os
from datetime import datetime
from database import Database
from auth import Auth
from dotenv import load_dotenv

load_dotenv('.env.local')

app = Flask(__name__)
CORS(app, origins=os.getenv('CORS_ORIGINS', 'http://localhost:5173,http://localhost:3000').split(','))

# Configuration
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png', 'webp'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

# ============ MIDDLEWARE ============

def require_auth(f):
    """Decorator to require authentication"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        
        if not auth_header.startswith('Bearer '):
            return jsonify({'error': 'Unauthorized'}), 401
        
        token = auth_header[7:]  # Remove "Bearer "
        user = Auth.get_current_user(token)
        
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        # Store user in request context
        request.current_user = user
        return f(*args, **kwargs)
    
    return decorated_function

def handle_errors(f):
    """Decorator to handle errors"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception as e:
            print(f"Internal error: {e}")
            return jsonify({'error': 'Internal server error'}), 500
    
    return decorated_function

# ============ AUTHENTICATION ROUTES ============

@app.route('/api/auth/signup', methods=['POST'])
@handle_errors
def signup():
    """Sign up a new user"""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    name = data.get('name', '')
    email = data.get('email', '')
    password = data.get('password', '')
    
    if not all([name, email, password]):
        return jsonify({'error': 'Missing required fields'}), 400
    
    user = Auth.signup(name, email, password)
    token = Auth.create_session_token(user['id'])
    
    return jsonify({
        'success': True,
        'user': user,
        'token': token
    }), 201

@app.route('/api/auth/signin', methods=['POST'])
@handle_errors
def signin():
    """Sign in a user"""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    email = data.get('email', '')
    password = data.get('password', '')
    
    if not all([email, password]):
        return jsonify({'error': 'Missing required fields'}), 400
    
    result = Auth.signin(email, password)
    return jsonify(result), 200

# ============ EVENT ROUTES ============

@app.route('/api/events', methods=['GET'])
@handle_errors
def get_events():
    """Get all events with optional category filter"""
    category_id = request.args.get('categoryId')
    
    if category_id:
        events = Database.execute_query(
            "SELECT * FROM events WHERE category_id = %s ORDER BY event_date ASC",
            (int(category_id),)
        )
    else:
        events = Database.execute_query("SELECT * FROM events ORDER BY event_date ASC")
    
    # Convert to list of dicts
    events_list = [dict(event) for event in events] if events else []
    
    return jsonify({'events': events_list}), 200

@app.route('/api/events/<int:event_id>', methods=['GET'])
@handle_errors
def get_event_details(event_id):
    """Get event details with time slots"""
    event = Database.execute_query(
        """
        SELECT e.*, c.name as category_name 
        FROM events e 
        LEFT JOIN event_categories c ON e.category_id = c.id 
        WHERE e.id = %s
        """,
        (event_id,),
        fetch_one=True
    )
    
    if not event:
        return jsonify({'error': 'Event not found'}), 404
    
    event_dict = dict(event)
    
    # Generate time slots (9 AM to 5 PM in 1-hour intervals)
    time_slots = [
        {'hour': h, 'label': f"{h:02d}:00", 'available': True}
        for h in range(9, 18)
    ]
    
    return jsonify({
        'event': event_dict,
        'timeSlots': time_slots
    }), 200

@app.route('/api/events/register', methods=['POST'])
@require_auth
@handle_errors
def register_event():
    """Register student for event"""
    data = request.get_json()
    user_id = request.current_user['id']
    
    if not data or 'eventId' not in data:
        return jsonify({'error': 'Missing eventId'}), 400
    
    event_id = data['eventId']
    
    # Check if already registered
    existing = Database.execute_query(
        "SELECT id FROM event_registrations WHERE event_id = %s AND student_id = %s",
        (event_id, user_id),
        fetch_one=True
    )
    
    if existing:
        return jsonify({'error': 'Already registered for this event'}), 400
    
    # Register for event
    Database.execute_insert_update_delete(
        """
        INSERT INTO event_registrations (event_id, student_id)
        VALUES (%s, %s)
        """,
        (event_id, user_id)
    )
    
    # Update registration count
    Database.execute_insert_update_delete(
        """
        UPDATE events 
        SET registration_count = registration_count + 1 
        WHERE id = %s
        """,
        (event_id,)
    )
    
    return jsonify({'success': True}), 200

@app.route('/api/events/attend', methods=['POST'])
@require_auth
@handle_errors
def mark_attendance():
    """Mark event attendance and award points"""
    data = request.get_json()
    user_id = request.current_user['id']
    
    if not data or 'eventId' not in data:
        return jsonify({'error': 'Missing eventId'}), 400
    
    event_id = data['eventId']
    points_awarded = 10
    
    # Insert attendance record
    Database.execute_insert_update_delete(
        """
        INSERT INTO attendances (event_id, student_id, points_awarded)
        VALUES (%s, %s, %s)
        """,
        (event_id, user_id, points_awarded)
    )
    
    # Update student points and events attended
    Database.execute_insert_update_delete(
        """
        UPDATE students 
        SET campus_points = campus_points + %s,
            total_events_attended = total_events_attended + 1
        WHERE id = %s
        """,
        (points_awarded, user_id)
    )
    
    # Get updated student
    student = Database.execute_query(
        "SELECT campus_points, total_events_attended FROM students WHERE id = %s",
        (user_id,),
        fetch_one=True
    )
    
    student_dict = dict(student)
    
    return jsonify({
        'success': True,
        'pointsAwarded': points_awarded,
        'newTotal': student_dict['campus_points'],
        'eventsAttended': student_dict['total_events_attended']
    }), 200

# ============ STUDENT ROUTES ============

@app.route('/api/students/<int:student_id>', methods=['GET'])
@handle_errors
def get_student(student_id):
    """Get student profile with badge calculation"""
    student = Database.execute_query(
        """
        SELECT id, name, email, campus_points, total_events_attended, 
               badge_level, profile_image_url, bio
        FROM students 
        WHERE id = %s
        """,
        (student_id,),
        fetch_one=True
    )
    
    if not student:
        return jsonify({'error': 'Student not found'}), 404
    
    student_dict = dict(student)
    
    # Get registered events
    registered = Database.execute_query(
        """
        SELECT e.id, e.title, e.event_date, e.event_hour, e.location
        FROM events e
        JOIN event_registrations er ON e.id = er.event_id
        WHERE er.student_id = %s
        """,
        (student_id,)
    )
    
    # Get attended events
    attended = Database.execute_query(
        """
        SELECT e.id, e.title, e.event_date, e.event_hour, a.points_awarded
        FROM events e
        JOIN attendances a ON e.id = a.event_id
        WHERE a.student_id = %s
        """,
        (student_id,)
    )
    
    # Calculate badge progress
    progress = Auth.get_badge_progress(student_dict['campus_points'])
    
    return jsonify({
        'student': student_dict,
        'registeredEvents': [dict(e) for e in registered] if registered else [],
        'attendedEvents': [dict(e) for e in attended] if attended else [],
        'progress': progress
    }), 200

@app.route('/api/students/<int:student_id>', methods=['PUT'])
@require_auth
@handle_errors
def update_student(student_id):
    """Update student profile"""
    if request.current_user['id'] != student_id:
        return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    
    updates = []
    params = []
    
    if 'name' in data:
        updates.append('name = %s')
        params.append(data['name'])
    
    if 'bio' in data:
        updates.append('bio = %s')
        params.append(data['bio'])
    
    if 'profileImageUrl' in data:
        updates.append('profile_image_url = %s')
        params.append(data['profileImageUrl'])
    
    if not updates:
        return jsonify({'error': 'No updates provided'}), 400
    
    params.append(student_id)
    
    query = f"UPDATE students SET {', '.join(updates)} WHERE id = %s"
    Database.execute_insert_update_delete(query, params)
    
    return jsonify({'success': True}), 200

# ============ RECOMMENDATIONS ROUTE ============

@app.route('/api/recommendations', methods=['GET'])
@handle_errors
def get_recommendations():
    """Get personalized recommendations for student"""
    student_id = request.args.get('studentId')
    
    if not student_id:
        return jsonify({'error': 'Missing studentId'}), 400
    
    # Get categories of attended events
    attended_categories = Database.execute_query(
        """
        SELECT DISTINCT e.category_id
        FROM events e
        JOIN attendances a ON e.id = a.event_id
        WHERE a.student_id = %s
        """,
        (int(student_id),)
    )
    
    category_ids = [c['category_id'] for c in attended_categories] if attended_categories else []
    
    # Find recommendations
    if category_ids:
        placeholders = ','.join(['%s'] * len(category_ids))
        recommendations = Database.execute_query(
            f"""
            SELECT e.* FROM events e
            WHERE e.category_id IN ({placeholders})
            AND e.id NOT IN (
                SELECT event_id FROM event_registrations WHERE student_id = %s
            )
            ORDER BY e.registration_count DESC
            LIMIT 3
            """,
            category_ids + [int(student_id)]
        )
    else:
        # Fall back to popular events
        recommendations = Database.execute_query(
            """
            SELECT e.* FROM events e
            WHERE e.id NOT IN (
                SELECT event_id FROM event_registrations WHERE student_id = %s
            )
            ORDER BY e.registration_count DESC
            LIMIT 3
            """,
            (int(student_id),)
        )
    
    return jsonify({
        'recommendations': [dict(e) for e in recommendations] if recommendations else []
    }), 200

# ============ ANALYTICS ROUTES ============

@app.route('/api/analytics/peak-hours', methods=['GET'])
@handle_errors
def get_peak_hours():
    """Get peak attendance hours"""
    data = Database.execute_query(
        """
        SELECT EXTRACT(HOUR FROM attended_at) as hour, COUNT(*) as attendance_count
        FROM attendances
        GROUP BY EXTRACT(HOUR FROM attended_at)
        ORDER BY hour ASC
        """
    )
    
    # Create 24-hour dataset
    hours_data = {}
    for d in data:
        if d['hour'] is not None:
            hours_data[int(d['hour'])] = d['attendance_count']
    
    result = [
        {'hour': h, 'attendance_count': hours_data.get(h, 0)}
        for h in range(24)
    ]
    
    return jsonify({'data': result}), 200

@app.route('/api/analytics/low-interest', methods=['GET'])
@handle_errors
def get_low_interest():
    """Get low interest events"""
    data = Database.execute_query(
        """
        SELECT e.id, e.title, e.registration_count
        FROM events e
        WHERE e.registration_count < 5
        ORDER BY e.registration_count ASC
        LIMIT 10
        """
    )
    
    result = [
        {
            'id': d['id'],
            'title': d['title'],
            'registration_count': d['registration_count'],
            'low_interest': d['registration_count'] < 3
        }
        for d in data
    ] if data else []
    
    return jsonify({'data': result}), 200

# ============ CATEGORIES ROUTE ============

@app.route('/api/categories', methods=['GET'])
@handle_errors
def get_categories():
    """Get all event categories"""
    categories = Database.execute_query("SELECT * FROM event_categories")
    
    return jsonify({
        'categories': [dict(c) for c in categories] if categories else []
    }), 200

# ============ UPLOAD ROUTE ============

@app.route('/api/upload', methods=['POST'])
@require_auth
@handle_errors
def upload_file():
    """Upload profile image"""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    # Validate file size
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        return jsonify({'error': 'File too large'}), 400
    
    # Validate file type
    if '.' not in file.filename or file.filename.rsplit('.', 1)[1].lower() not in ALLOWED_EXTENSIONS:
        return jsonify({'error': 'Invalid file type'}), 400
    
    # Save file
    filename = secure_filename(f"{request.current_user['id']}_{datetime.now().timestamp()}_{file.filename}")
    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    
    return jsonify({
        'success': True,
        'url': f'/uploads/{filename}',
        'filename': filename
    }), 200

@app.route('/uploads/<filename>', methods=['GET'])
def get_upload(filename):
    """Serve uploaded file"""
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ============ HEALTH CHECK ============

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'ok', 'timestamp': datetime.utcnow().isoformat()}), 200

# ============ ERROR HANDLERS ============

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500

# ============ INITIALIZATION ============

if __name__ == '__main__':
    # Initialize database
    Database.init_db()
    
    # Run Flask app
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('NODE_ENV') == 'development'
    
    app.run(host='0.0.0.0', port=port, debug=debug)
