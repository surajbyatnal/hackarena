import os
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2 import sql
from dotenv import load_dotenv

load_dotenv('.env.local')

DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql://postgres:postgres@localhost:5432/campus_events')

class Database:
    """Database connection manager for PostgreSQL"""
    
    @staticmethod
    def get_connection():
        """Get a database connection"""
        try:
            conn = psycopg2.connect(DATABASE_URL)
            return conn
        except (Exception, psycopg2.DatabaseError) as error:
            print(f"Database connection error: {error}")
            raise

    @staticmethod
    def execute_query(query, params=None, fetch_one=False):
        """Execute a SELECT query and return results"""
        conn = Database.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            
            if fetch_one:
                result = cursor.fetchone()
            else:
                result = cursor.fetchall()
            conn.commit()
            return result
        except Exception as e:
            conn.rollback()
            print(f"Query error: {e}")
            raise
        finally:
            cursor.close()
            conn.close()

    @staticmethod
    def execute_insert_update_delete(query, params=None):
        """Execute INSERT/UPDATE/DELETE query"""
        conn = Database.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            
            conn.commit()
            
            # Get the inserted/updated row if returning clause exists
            if cursor.description:
                result = cursor.fetchall()
                return result if result else {'success': True}
            else:
                return {'success': True}
        except Exception as e:
            conn.rollback()
            print(f"Mutation error: {e}")
            raise
        finally:
            cursor.close()
            conn.close()

    @staticmethod
    def init_db():
        """Initialize database schema"""
        schema = """
        -- Event Categories
        CREATE TABLE IF NOT EXISTS event_categories (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            color VARCHAR(20),
            icon VARCHAR(50)
        );

        -- Students
        CREATE TABLE IF NOT EXISTS students (
            id SERIAL PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            email VARCHAR(255) UNIQUE NOT NULL,
            password_hash VARCHAR(255),
            campus_points INT DEFAULT 0,
            total_events_attended INT DEFAULT 0,
            badge_level VARCHAR(50) DEFAULT 'Bronze',
            profile_image_url VARCHAR(500),
            bio TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Events
        CREATE TABLE IF NOT EXISTS events (
            id SERIAL PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            category_id INT,
            event_date DATE NOT NULL,
            event_hour INT,
            location VARCHAR(255),
            capacity INT,
            registration_count INT DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (category_id) REFERENCES event_categories(id)
        );

        -- Event Registrations
        CREATE TABLE IF NOT EXISTS event_registrations (
            id SERIAL PRIMARY KEY,
            event_id INT NOT NULL,
            student_id INT NOT NULL,
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (event_id) REFERENCES events(id),
            FOREIGN KEY (student_id) REFERENCES students(id),
            UNIQUE (event_id, student_id)
        );

        -- Attendances
        CREATE TABLE IF NOT EXISTS attendances (
            id SERIAL PRIMARY KEY,
            event_id INT NOT NULL,
            student_id INT NOT NULL,
            points_awarded INT DEFAULT 10,
            attended_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (event_id) REFERENCES events(id),
            FOREIGN KEY (student_id) REFERENCES students(id)
        );

        -- Auth.js tables
        CREATE TABLE IF NOT EXISTS accounts (
            id SERIAL PRIMARY KEY,
            user_id INT,
            type VARCHAR(100),
            provider VARCHAR(100),
            provider_account_id VARCHAR(255),
            refresh_token TEXT,
            access_token TEXT,
            expires_at INT,
            token_type VARCHAR(50),
            scope TEXT,
            id_token TEXT,
            session_state TEXT,
            FOREIGN KEY (user_id) REFERENCES students(id),
            UNIQUE (provider, provider_account_id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id SERIAL PRIMARY KEY,
            session_token VARCHAR(255) UNIQUE NOT NULL,
            user_id INT,
            expires TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES students(id)
        );

        CREATE TABLE IF NOT EXISTS verification_tokens (
            id SERIAL PRIMARY KEY,
            email VARCHAR(255) NOT NULL,
            token VARCHAR(255) UNIQUE NOT NULL,
            expires TIMESTAMP
        );

        -- Create indexes
        CREATE INDEX IF NOT EXISTS idx_events_category_id ON events(category_id);
        CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);
        CREATE INDEX IF NOT EXISTS idx_registrations_student ON event_registrations(student_id);
        CREATE INDEX IF NOT EXISTS idx_registrations_event ON event_registrations(event_id);
        CREATE INDEX IF NOT EXISTS idx_attendances_student ON attendances(student_id);
        CREATE INDEX IF NOT EXISTS idx_attendances_event ON attendances(event_id);
        CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);
        """
        
        conn = Database.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(schema)
            conn.commit()
            print("Database schema initialized")
        except Exception as e:
            conn.rollback()
            print(f"Schema error: {e}")
        finally:
            cursor.close()
            conn.close()
