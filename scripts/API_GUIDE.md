# ElasticStack NLP Lab REST API Guide

A comprehensive REST API built with FastAPI demonstrating modern web service best practices with NLP and Elasticsearch functionality.

## 🚀 Quick Start

### Start the API Server
```bash
cd scripts/
python rest_api.py
```

**Server will be available at:**
- 🌐 **API Base URL**: http://localhost:8000
- 📚 **Interactive Documentation**: http://localhost:8000/docs
- 📖 **Alternative Documentation**: http://localhost:8000/redoc
- ❤️ **Health Check**: http://localhost:8000/api/health

### Default Credentials
```
Username: admin
Password: admin123
```

## 🔐 Authentication

### Get Access Token
**Endpoint:** `POST /api/auth/token`

```bash
curl -X POST "http://localhost:8000/api/auth/token" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "admin",
    "password": "admin123"
  }'
```

**Response:**
```json
{
  "success": true,
  "message": "Authentication successful",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": {
    "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
    "token_type": "bearer",
    "expires_in": 1800
  }
}
```

### Using the Token
Include the token in the `Authorization` header for all subsequent requests:
```bash
curl -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  http://localhost:8000/api/items
```

### Get Current User Info
**Endpoint:** `GET /api/auth/me`

```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/auth/me
```

## 📊 Health & Status

### Health Check
**Endpoint:** `GET /api/health`

```bash
curl http://localhost:8000/api/health
```

**Response:**
```json
{
  "success": true,
  "status": "healthy",
  "version": "1.0.0",
  "uptime_seconds": 3600.5,
  "message": "API is running normally",
  "timestamp": "2025-01-05T10:30:00Z"
}
```

## 📝 Items Management (CRUD Operations)

### List Items with Pagination
**Endpoint:** `GET /api/items`

**Query Parameters:**
- `page` (int): Page number (default: 1)
- `page_size` (int): Items per page (default: 10, max: 100)
- `category` (string): Filter by category (general, nlp, elasticsearch, crawling)
- `status` (string): Filter by status (active, inactive, pending)
- `search` (string): Search in name and description

```bash
# Basic request
curl -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/items"

# With filters and pagination
curl -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/items?page=1&page_size=5&category=nlp&status=active&search=sample"
```

**Response:**
```json
{
  "success": true,
  "message": "Retrieved 5 items",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": [
    {
      "id": 1,
      "name": "Sample Item 1",
      "description": "This is a sample item #1 for demonstration",
      "category": "general",
      "status": "active",
      "tags": ["tag1", "sample"],
      "metadata": {"sample": true, "index": 1},
      "created_at": "2025-01-05T10:00:00Z",
      "updated_at": "2025-01-05T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "page_size": 5,
    "total_items": 10,
    "total_pages": 2,
    "has_next": true,
    "has_previous": false
  }
}
```

### Get Single Item
**Endpoint:** `GET /api/items/{item_id}`

```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/items/1
```

### Create New Item
**Endpoint:** `POST /api/items`

```bash
curl -X POST "http://localhost:8000/api/items" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My New Item",
    "description": "A comprehensive item for testing API functionality",
    "category": "nlp",
    "status": "active",
    "tags": ["new", "test", "api"],
    "metadata": {
      "priority": "high",
      "department": "research"
    }
  }'
```

**Response:**
```json
{
  "success": true,
  "message": "Item 11 created successfully",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": {
    "id": 11,
    "name": "My New Item",
    "description": "A comprehensive item for testing API functionality",
    "category": "nlp",
    "status": "active",
    "tags": ["new", "test", "api"],
    "metadata": {
      "priority": "high",
      "department": "research"
    },
    "created_at": "2025-01-05T10:30:00Z",
    "updated_at": "2025-01-05T10:30:00Z"
  }
}
```

### Update Item
**Endpoint:** `PUT /api/items/{item_id}`

```bash
curl -X PUT "http://localhost:8000/api/items/1" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Updated Item Name",
    "status": "inactive",
    "tags": ["updated", "modified"]
  }'
```

### Delete Item
**Endpoint:** `DELETE /api/items/{item_id}`

```bash
curl -X DELETE "http://localhost:8000/api/items/1" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Response:**
```json
{
  "success": true,
  "message": "Item 1 'Sample Item 1' deleted successfully",
  "timestamp": "2025-01-05T10:30:00Z"
}
```

## 📁 File Management

### Upload File
**Endpoint:** `POST /api/upload`

```bash
# Upload a file with description
curl -X POST "http://localhost:8000/api/upload" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -F "file=@/path/to/your/document.pdf" \
  -F "description=Important project document"

# Upload without description
curl -X POST "http://localhost:8000/api/upload" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -F "file=@/path/to/data.json"
```

**Response:**
```json
{
  "success": true,
  "message": "File 'document.pdf' uploaded successfully",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": {
    "id": 1,
    "filename": "document.pdf",
    "content_type": "application/pdf",
    "size": 1048576,
    "description": "Important project document",
    "upload_date": "2025-01-05T10:30:00Z",
    "download_count": 0
  }
}
```

### Download File
**Endpoint:** `GET /api/download/{file_id}`

```bash
# Download and save to file
curl -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/download/1" \
  --output downloaded_file.pdf

# Download and view info
curl -I -H "Authorization: Bearer YOUR_TOKEN" \
  "http://localhost:8000/api/download/1"
```

### List Uploaded Files
**Endpoint:** `GET /api/files`

```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/files
```

**Response:**
```json
[
  {
    "id": 1,
    "filename": "document.pdf",
    "content_type": "application/pdf",
    "size": 1048576,
    "description": "Important project document",
    "upload_date": "2025-01-05T10:30:00Z",
    "download_count": 3
  }
]
```

## 🧠 NLP Processing

### Named Entity Recognition (NER)
**Endpoint:** `POST /api/nlp/ner`

```bash
curl -X POST "http://localhost:8000/api/nlp/ner" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Apple Inc. was founded by Steve Jobs in Cupertino, California in 1976.",
    "mode": "spacy",
    "model": "fr_core_news_lg"
  }'
```

**Available NER Modes & Models:**
- **SpaCy**: `fr_core_news_sm`, `fr_core_news_md`, `fr_core_news_lg`
- **Transformers**: `Jean-Baptiste/camembert-ner`
- **Flair**: `flair/ner-french`, `flair/ner-english`, `flair/ner-english-large`

**Response:**
```json
{
  "success": true,
  "message": "NER processing completed successfully",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": {
    "mode": "spacy",
    "model": "fr_core_news_lg",
    "text": "Apple Inc. was founded by Steve Jobs...",
    "entities": {
      "ORG": ["Apple Inc."],
      "PER": ["Steve Jobs"],
      "LOC": ["Cupertino", "California"],
      "DATE": ["1976"]
    },
    "total_entities": 4
  }
}
```

### Keyword Extraction
**Endpoint:** `POST /api/nlp/keywords`

```bash
curl -X POST "http://localhost:8000/api/nlp/keywords" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Machine learning and artificial intelligence are transforming the technology industry with innovative solutions.",
    "mode": "keybert",
    "model": "distilbert-base-nli-mean-tokens",
    "score_threshold": 0.3
  }'
```

**Available Keyword Modes & Models:**
- **KeyBERT**: `distilbert-base-nli-mean-tokens`, `sentence-transformers/all-MiniLM-L6-v2`
- **TextRank**: `en_core_web_sm`, `fr_core_news_sm`, `fr_core_news_md`
- **SpaCy POS**: `en_core_web_sm`, `fr_core_news_sm`, `fr_core_news_md`

**Response:**
```json
{
  "success": true,
  "message": "Keyword extraction completed successfully",
  "timestamp": "2025-01-05T10:30:00Z",
  "data": {
    "mode": "keybert",
    "model": "distilbert-base-nli-mean-tokens",
    "text": "Machine learning and artificial intelligence...",
    "keywords": [
      ["machine learning", 0.85],
      ["artificial intelligence", 0.82],
      ["technology industry", 0.67],
      ["innovative solutions", 0.45]
    ],
    "total_keywords": 4,
    "warning_message": null
  }
}
```

### Get NLP Configuration
**Endpoint:** `GET /api/nlp/config/{process_type}`

```bash
# Get NER configuration
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/nlp/config/ner

# Get keyword extraction configuration
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/nlp/config/keyword
```

## 🚨 Error Handling

### Standard Error Response Format

All errors follow a consistent structure:

```json
{
  "success": false,
  "message": "Error description",
  "error_code": "ERROR_TYPE",
  "timestamp": "2025-01-05T10:30:00Z"
}
```

### Common HTTP Status Codes

| Status | Code | Description |
|--------|------|-------------|
| ✅ | 200 | Success |
| ✅ | 201 | Created |
| ❌ | 400 | Bad Request (validation error) |
| ❌ | 401 | Unauthorized (invalid/missing token) |
| ❌ | 404 | Not Found |
| ❌ | 422 | Validation Error |
| ❌ | 500 | Internal Server Error |

### Validation Error Example

```json
{
  "success": false,
  "message": "Validation failed",
  "error_code": "VALIDATION_ERROR",
  "timestamp": "2025-01-05T10:30:00Z",
  "validation_errors": [
    {
      "field": "name",
      "message": "ensure this value has at least 1 characters",
      "invalid_value": ""
    },
    {
      "field": "category",
      "message": "value is not a valid enumeration member",
      "invalid_value": "invalid_category"
    }
  ]
}
```

## 📋 Request/Response Examples

### Item Data Structure

```json
{
  "id": 1,
  "name": "Sample Item",
  "description": "A sample item for demonstration",
  "category": "general",  // general, nlp, elasticsearch, crawling
  "status": "active",     // active, inactive, pending
  "tags": ["sample", "demo"],
  "metadata": {
    "key": "value",
    "priority": "high"
  },
  "created_at": "2025-01-05T10:00:00Z",
  "updated_at": "2025-01-05T10:00:00Z"
}
```

### Validation Rules

| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| name | string | ✅ | 1-255 characters |
| description | string | ❌ | max 1000 characters |
| category | enum | ❌ | general, nlp, elasticsearch, crawling |
| status | enum | ❌ | active, inactive, pending |
| tags | array | ❌ | max 10 tags |
| metadata | object | ❌ | any key-value pairs |

## 🐍 Python Client Example

```python
import requests
import json
from typing import Optional, Dict, Any

class NLPLabAPIClient:
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.token: Optional[str] = None
    
    def authenticate(self, username: str = "admin", password: str = "admin123") -> bool:
        """Authenticate and store the access token"""
        response = requests.post(
            f"{self.base_url}/api/auth/token",
            json={"username": username, "password": password}
        )
        if response.status_code == 200:
            self.token = response.json()["data"]["access_token"]
            return True
        return False
    
    def _headers(self) -> Dict[str, str]:
        """Get headers with authentication"""
        if not self.token:
            raise ValueError("Not authenticated. Call authenticate() first.")
        return {"Authorization": f"Bearer {self.token}"}
    
    # Items Management
    def get_items(self, page: int = 1, page_size: int = 10, **filters) -> Dict[str, Any]:
        """Get paginated list of items"""
        params = {"page": page, "page_size": page_size, **filters}
        response = requests.get(
            f"{self.base_url}/api/items",
            params=params,
            headers=self._headers()
        )
        return response.json()
    
    def create_item(self, item_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new item"""
        response = requests.post(
            f"{self.base_url}/api/items",
            json=item_data,
            headers=self._headers()
        )
        return response.json()
    
    def update_item(self, item_id: int, update_data: Dict[str, Any]) -> Dict[str, Any]:
        """Update an existing item"""
        response = requests.put(
            f"{self.base_url}/api/items/{item_id}",
            json=update_data,
            headers=self._headers()
        )
        return response.json()
    
    # File Management
    def upload_file(self, file_path: str, description: Optional[str] = None) -> Dict[str, Any]:
        """Upload a file"""
        files = {"file": open(file_path, "rb")}
        data = {"description": description} if description else {}
        response = requests.post(
            f"{self.base_url}/api/upload",
            files=files,
            data=data,
            headers=self._headers()
        )
        files["file"].close()
        return response.json()
    
    def download_file(self, file_id: int, save_path: str) -> bool:
        """Download a file"""
        response = requests.get(
            f"{self.base_url}/api/download/{file_id}",
            headers=self._headers()
        )
        if response.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(response.content)
            return True
        return False
    
    # NLP Processing
    def process_ner(self, text: str, mode: str = "spacy", model: str = "fr_core_news_lg") -> Dict[str, Any]:
        """Process text with Named Entity Recognition"""
        response = requests.post(
            f"{self.base_url}/api/nlp/ner",
            json={"text": text, "mode": mode, "model": model},
            headers=self._headers()
        )
        return response.json()
    
    def extract_keywords(self, text: str, mode: str = "keybert", 
                        model: str = "distilbert-base-nli-mean-tokens",
                        score_threshold: Optional[float] = None) -> Dict[str, Any]:
        """Extract keywords from text"""
        data = {"text": text, "mode": mode, "model": model}
        if score_threshold is not None:
            data["score_threshold"] = score_threshold
        
        response = requests.post(
            f"{self.base_url}/api/nlp/keywords",
            json=data,
            headers=self._headers()
        )
        return response.json()


# Usage Example
if __name__ == "__main__":
    client = NLPLabAPIClient()
    
    # Authenticate
    if client.authenticate():
        print("✅ Authentication successful")
        
        # Create an item
        new_item = client.create_item({
            "name": "Python Client Test",
            "description": "Item created via Python client",
            "category": "nlp",
            "tags": ["python", "client", "test"]
        })
        print(f"✅ Created item: {new_item['data']['name']}")
        
        # Process text with NER
        ner_result = client.process_ner(
            text="Paris is the capital of France and home to the Eiffel Tower.",
            mode="spacy",
            model="fr_core_news_lg"
        )
        print(f"✅ NER entities found: {ner_result['data']['total_entities']}")
        
        # Extract keywords
        keyword_result = client.extract_keywords(
            text="Machine learning and artificial intelligence are revolutionizing data science.",
            mode="keybert",
            score_threshold=0.3
        )
        print(f"✅ Keywords extracted: {keyword_result['data']['total_keywords']}")
        
    else:
        print("❌ Authentication failed")
```

## 🔧 Configuration & Environment

### Environment Variables
- `SECRET_KEY`: JWT secret key (change in production)
- `ACCESS_TOKEN_EXPIRE_MINUTES`: Token expiration time (default: 30)

### Security Considerations
1. **Change default credentials** in production
2. **Use HTTPS** in production environments
3. **Set strong SECRET_KEY** for JWT signing
4. **Implement rate limiting** for production use
5. **Validate file uploads** (type, size limits)

## 📖 Interactive Documentation

Visit http://localhost:8000/docs for:
- 🎯 **Try It Out**: Test endpoints directly in browser
- 📝 **Schema Explorer**: View all request/response models
- 🔍 **Search**: Find endpoints quickly
- 📋 **Export**: Download API specification

## 🚀 Production Deployment

```bash
# Install production dependencies
pip install gunicorn

# Run with Gunicorn
gunicorn rest_api:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000

# Or with Docker
docker build -t nlp-lab-api .
docker run -p 8000:8000 nlp-lab-api
```

---

**🎉 Happy API Testing!**

For issues or questions, refer to the interactive documentation at `/docs` or check the server logs.