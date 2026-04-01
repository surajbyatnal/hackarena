import jwt
import os
from datetime import datetime, timedelta
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHash
from dotenv import load_dotenv
from database import Database

load_dotenv('.env.local')

AUTH_SECRET = os.getenv('AUTH_SECRET', 'your-secret-key-change-this')
ALGORITHM = 'HS256'
TOKEN_EXPIRY = 30  # days

class Auth:
    """Authentication and password utilities"""
    
    ph = PasswordHasher()

    @staticmethod
    def hash_password(password):
        """Hash a password using Argon2"""
        return Auth.ph.hash(password)

    @staticmethod
    def verify_password(password, hash_):
        """Verify a password against its hash"""
        try:
            Auth.ph.verify(hash_, password)
            return True
        except (VerifyMismatchError, InvalidHash):
            return False

    @staticmethod
    def create_session_token(user_id):
        """Create a JWT session token"""
        payload = {
            'sub': str(user_id),
            'iat': datetime.utcnow(),
            'exp': datetime.utcnow() + timedelta(days=TOKEN_EXPIRY)
        }
        token = jwt.encode(payload, AUTH_SECRET, algorithm=ALGORITHM)
        return token

    @staticmethod
    def verify_token(token):
        """Verify a JWT token and return the user_id"""
        try:
            payload = jwt.decode(token, AUTH_SECRET, algorithms=[ALGORITHM])
            return payload.get('sub')
        except jwt.InvalidTokenError:
            return None

    @staticmethod
    def signup(name, email, password):
        """Create a new user account"""
        # Check if user exists
        existing = Database.execute_query(
            "SELECT id FROM students WHERE email = %s",
            (email,),
            fetch_one=True
        )
        
        if existing:
            raise ValueError("User already exists")
        
        # Hash password
        password_hash = Auth.hash_password(password)
        
        # Create user
        result = Database.execute_insert_update_delete(
            """
            INSERT INTO students (name, email, password_hash, badge_level)
            VALUES (%s, %s, %s, %s)
            RETURNING id, email, name
            """,
            (name, email, password_hash, 'Bronze')
        )
        
        if result:
            user = result[0] if isinstance(result, list) else result
            return user
        return None

    @staticmethod
    def signin(email, password):
        """Authenticate a user and return session token"""
        # Get user
        user = Database.execute_query(
            "SELECT id, password_hash FROM students WHERE email = %s",
            (email,),
            fetch_one=True
        )
        
        if not user:
            raise ValueError("Invalid email or password")
        
        # Verify password
        if not Auth.verify_password(password, user['password_hash']):
            raise ValueError("Invalid email or password")
        
        # Create token
        token = Auth.create_session_token(user['id'])
        return {
            'token': token,
            'user': {
                'id': user['id'],
                'email': email
            }
        }

    @staticmethod
    def get_current_user(token):
        """Get current user from token"""
        if not token:
            return None
        
        user_id = Auth.verify_token(token)
        if not user_id:
            return None
        
        # Get user details
        user = Database.execute_query(
            "SELECT id, name, email FROM students WHERE id = %s",
            (int(user_id),),
            fetch_one=True
        )
        
        return user

    @staticmethod
    def calculate_badge_level(campus_points):
        """Calculate badge level based on points"""
        if campus_points >= 20:
            return 'Platinum'
        elif campus_points >= 10:
            return 'Gold'
        elif campus_points >= 5:
            return 'Silver'
        else:
            return 'Bronze'

    @staticmethod
    def get_badge_progress(campus_points):
        """Get badge progression data"""
        badges = [
            {'name': 'Bronze', 'min': 0, 'max': 4},
            {'name': 'Silver', 'min': 5, 'max': 9},
            {'name': 'Gold', 'min': 10, 'max': 19},
            {'name': 'Platinum', 'min': 20, 'max': float('inf')}
        ]
        
        current_badge = Auth.calculate_badge_level(campus_points)
        current = next((b for b in badges if b['name'] == current_badge), badges[0])
        next_badge = next((b for b in badges if b['min'] > campus_points), None)
        
        if not next_badge:
            return {
                'current': current['name'],
                'next': 'Platinum',
                'currentPoints': campus_points,
                'nextThreshold': 20,
                'percentage': 100
            }
        
        points_in_current = campus_points - current['min']
        points_needed = next_badge['min'] - current['min']
        percentage = int((points_in_current / points_needed) * 100) if points_needed > 0 else 0
        
        return {
            'current': current['name'],
            'next': next_badge['name'],
            'currentPoints': campus_points,
            'nextThreshold': next_badge['min'],
            'percentage': min(percentage, 100)
        }
