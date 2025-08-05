# REST API Documentation

A comprehensive REST API sample demonstrating best practices with Python FastAPI, including OpenAPI documentation, authentication, file handling, and NLP integration.

## Features

- **FastAPI Framework**: Modern, fast web framework with automatic OpenAPI documentation
- **JWT Authentication**: Secure token-based authentication
- **CRUD Operations**: Complete Create, Read, Update, Delete operations
- **File Handling**: Upload/download with proper content-type handling (octet-stream)
- **NLP Integration**: Named Entity Recognition and Keyword Extraction endpoints
- **Data Validation**: Pydantic models for request/response validation
- **Error Handling**: Structured error responses with proper HTTP status codes
- **Pagination**: Efficient data pagination with metadata
- **CORS Support**: Cross-origin resource sharing enabled
- **Logging**: Structured logging throughout the application

## Quick Start

### 1. Install Dependencies

```bash
cd scripts/
pip install -r requirements.txt
```

### 2. Run the API Server

```bash
python rest_api.py
```

The API will be available at:
- **API Base URL**: http://localhost:8000
- **Interactive Documentation**: http://localhost:8000/docs
- **Alternative Documentation**: http://localhost:8000/redoc

### 3. Authentication

Get an access token using the default credentials:

```bash
curl -X POST "http://localhost:8000/api/auth/token" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "admin",
    "password": "admin123"
  }'
```

Response:
```json
{
  "success": true,
  "message": "Authentication successful",
  "timestamp": "2025-01-XX...",
  "data": {
    "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
    "token_type": "bearer",
    "expires_in": 1800
  }
}
```

Use the token in subsequent requests:
```bash
curl -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  http://localhost:8000/api/items
```

## API Endpoints

### Health Check
- `GET /api/health` - Check API health status

### Authentication
- `POST /api/auth/token` - Get JWT access token
- `GET /api/auth/me` - Get current user information

### Items (CRUD Operations)
- `GET /api/items` - List items with pagination and filtering
- `GET /api/items/{id}` - Get specific item
- `POST /api/items` - Create new item (JSON request/response)
- `PUT /api/items/{id}` - Update item (JSON request/response)
- `DELETE /api/items/{id}` - Delete item

### File Handling
- `POST /api/upload` - Upload file (multipart/form-data → octet-stream response)
- `GET /api/download/{id}` - Download file (octet-stream response)
- `GET /api/files` - List uploaded files

### NLP Processing
- `POST /api/nlp/ner` - Named Entity Recognition (JSON request/response)
- `POST /api/nlp/keywords` - Keyword extraction (JSON request/response)
- `GET /api/nlp/config/{type}` - Get NLP model configurations

## Usage Examples

### 1. Basic CRUD Operations

#### Create an Item (POST)
```bash
curl -X POST "http://localhost:8000/api/items" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My New Item",
    "description": "A sample item for testing",
    "category": "general",
    "status": "active",
    "tags": ["sample", "test"],
    "metadata": {"key": "value"}
  }'
```

#### Get Items with Pagination (GET)
```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/items?page=1&page_size=5&category=general&search=sample"
```

#### Update an Item (PUT)
```bash
curl -X PUT "http://localhost:8000/api/items/1" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Updated Item Name",
    "status": "inactive"
  }'
```

### 2. File Upload/Download

#### Upload a File
```bash
curl -X POST "http://localhost:8000/api/upload" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -F "file=@/path/to/your/file.pdf" \
  -F "description=Sample PDF document"
```

#### Download a File
```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/download/1" \
  --output downloaded_file.pdf
```

### 3. NLP Processing

#### Named Entity Recognition
```bash
curl -X POST "http://localhost:8000/api/nlp/ner" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Apple Inc. was founded by Steve Jobs in Cupertino, California.",
    "mode": "spacy",
    "model": "fr_core_news_lg"
  }'
```

#### Keyword Extraction
```bash
curl -X POST "http://localhost:8000/api/nlp/keywords" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Machine learning and artificial intelligence are transforming the technology industry.",
    "mode": "keybert",
    "model": "distilbert-base-nli-mean-tokens",
    "score_threshold": 0.3
  }'
```

### 4. Error Handling Examples

All endpoints return structured error responses:

```json
{
  "success": false,
  "message": "Item not found",
  "timestamp": "2025-01-XX...",
  "error_code": "HTTP_404"
}
```

Validation errors include detailed field information:

```json
{
  "success": false,
  "message": "Validation failed",
  "error_code": "VALIDATION_ERROR",
  "validation_errors": [
    {
      "field": "name",
      "message": "ensure this value has at least 1 characters",
      "invalid_value": ""
    }
  ]
}
```

## Python Client Example

```python
import requests
import json

class APIClient:
    def __init__(self, base_url="http://localhost:8000"):
        self.base_url = base_url
        self.token = None
    
    def authenticate(self, username="admin", password="admin123"):
        response = requests.post(
            f"{self.base_url}/api/auth/token",
            json={"username": username, "password": password}
        )
        if response.status_code == 200:
            self.token = response.json()["data"]["access_token"]
            return True
        return False
    
    def headers(self):
        return {"Authorization": f"Bearer {self.token}"}
    
    def create_item(self, item_data):
        return requests.post(
            f"{self.base_url}/api/items",
            json=item_data,
            headers=self.headers()
        )
    
    def get_items(self, page=1, page_size=10):
        return requests.get(
            f"{self.base_url}/api/items",
            params={"page": page, "page_size": page_size},
            headers=self.headers()
        )
    
    def process_ner(self, text, mode="spacy", model="fr_core_news_lg"):
        return requests.post(
            f"{self.base_url}/api/nlp/ner",
            json={"text": text, "mode": mode, "model": model},
            headers=self.headers()
        )

# Usage
client = APIClient()
client.authenticate()

# Create an item
response = client.create_item({
    "name": "Python Client Test",
    "description": "Item created via Python client",
    "category": "general"
})
print(response.json())

# Process text with NER
ner_response = client.process_ner("Paris is the capital of France.")
print(ner_response.json())
```

## Security Considerations

1. **Change Default Credentials**: Update the `fake_users_db` in production
2. **Secret Key**: Replace `SECRET_KEY` with a secure random key
3. **HTTPS**: Use HTTPS in production environments
4. **Rate Limiting**: Consider adding rate limiting middleware
5. **Input Validation**: Pydantic models provide validation, but consider additional sanitization
6. **File Upload**: Implement file type validation and size limits in production

## Best Practices Implemented

1. **OpenAPI Documentation**: Automatic API documentation generation
2. **Type Hints**: Full type annotation throughout the codebase
3. **Error Handling**: Structured error responses with proper HTTP status codes
4. **Authentication**: JWT-based authentication with proper token validation
5. **Data Validation**: Pydantic models for request/response validation
6. **Logging**: Structured logging for debugging and monitoring
7. **Separation of Concerns**: Models, authentication, and business logic properly separated
8. **HTTP Standards**: Proper use of HTTP methods and status codes
9. **CORS**: Configured for cross-origin requests
10. **Async Support**: Built on async/await for better performance

## Integration with Existing Flask App

The REST API integrates seamlessly with the existing Flask NLP application:

- **NLP Functions**: Reuses existing `process_ner` and `process_keywords` functions
- **Model Configurations**: Accesses existing `PROCESSING_OPTIONS` configuration
- **Shared Dependencies**: Uses the same NLP libraries and models

You can run both the Flask web interface (`app.py`) and the REST API (`rest_api.py`) simultaneously on different ports for a complete solution.