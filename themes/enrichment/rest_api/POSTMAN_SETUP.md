# Postman Collection Setup Guide

Complete Postman collection for testing the ElasticStack NLP Lab REST API with automated authentication and environment variables.

## 📦 Files Included

1. **`NLP_Lab_API.postman_collection.json`** - Complete API collection
2. **`NLP_Lab_API.postman_environment.json`** - Environment variables
3. **`POSTMAN_SETUP.md`** - This setup guide

## 🚀 Quick Setup

### 1. Import Collection and Environment

**In Postman:**
1. Click **Import** button
2. Select **Files** tab
3. Import both files:
   - `NLP_Lab_API.postman_collection.json`
   - `NLP_Lab_API.postman_environment.json`

### 2. Set Environment

1. Click the environment dropdown (top right)
2. Select **"NLP Lab API Environment"**
3. Verify environment variables are loaded

### 3. Start API Server

```bash
cd scripts/
python rest_api.py
```

### 4. Test Authentication

1. Open the collection: **"ElasticStack NLP Lab REST API"**
2. Go to **Authentication** → **Login - Get JWT Token**
3. Click **Send**
4. ✅ Token should be automatically saved to environment

## 📋 Collection Structure

### 🔐 **Authentication**
- **Login - Get JWT Token** - Authenticate and auto-save token
- **Get Current User Info** - Verify token and user details

### 📊 **Health & Status**
- **Health Check** - API status (no auth required)

### 📝 **Items Management**
- **List Items (Basic)** - Default pagination
- **List Items (With Filters)** - Advanced filtering and search
- **Get Single Item** - Retrieve specific item
- **Create Item** - Create new item (auto-saves ID)
- **Update Item** - Modify existing item
- **Delete Item** - Remove item

### 📁 **File Management**
- **Upload File** - Upload with form-data (auto-saves file ID)
- **List Uploaded Files** - View all uploaded files
- **Download File** - Download as octet-stream

### 🧠 **NLP Processing**
- **Named Entity Recognition (SpaCy)** - English/French NER
- **Named Entity Recognition (Transformers)** - CamemBERT French NER
- **Named Entity Recognition (Flair)** - Flair English NER
- **Keyword Extraction (KeyBERT)** - BERT-based keywords
- **Keyword Extraction (TextRank)** - Graph-based keywords
- **Keyword Extraction (SpaCy POS)** - POS-based keywords
- **Get NER Configuration** - Available NER models
- **Get Keyword Configuration** - Available keyword models

### 🚨 **Error Handling Examples**
- **Unauthorized Request** - 401 error example
- **Invalid Item ID** - 404 error example
- **Validation Error** - 422 error example

## 🔧 Environment Variables

| Variable | Default Value | Description |
|----------|---------------|-------------|
| `base_url` | `http://localhost:8002` | API server base URL |
| `default_username` | `admin` | Login username |
| `default_password` | `admin123` | Login password |
| `jwt_token` | *(auto-set)* | JWT access token |
| `item_id` | `1` | Sample item ID for testing |
| `created_item_id` | *(auto-set)* | ID from create requests |
| `uploaded_file_id` | *(auto-set)* | ID from file uploads |

## 🎯 Automated Features

### **Auto-Token Management**
- Login request automatically saves JWT token
- Token used in all authenticated requests
- Pre-request script checks token expiration

### **Auto-ID Tracking**
- Created item IDs automatically saved
- Uploaded file IDs automatically saved
- Update/delete requests use saved IDs

### **Response Validation**
- Status code validation
- Response time checks
- JSON format validation
- Error logging for debugging

## 🧪 Testing Workflow

### **Complete API Test Sequence:**

1. **Health Check**
   ```
   Health & Status → Health Check
   ```

2. **Authentication**
   ```
   Authentication → Login - Get JWT Token
   Authentication → Get Current User Info
   ```

3. **CRUD Operations**
   ```
   Items Management → Create Item
   Items Management → List Items (Basic)
   Items Management → Get Single Item
   Items Management → Update Item
   Items Management → Delete Item
   ```

4. **File Operations**
   ```
   File Management → Upload File
   File Management → List Uploaded Files
   File Management → Download File
   ```

5. **NLP Processing**
   ```
   NLP Processing → Get NER Configuration
   NLP Processing → Named Entity Recognition (SpaCy)
   NLP Processing → Keyword Extraction (KeyBERT)
   ```

6. **Error Testing**
   ```
   Error Handling Examples → Unauthorized Request
   Error Handling Examples → Invalid Item ID
   Error Handling Examples → Validation Error
   ```

## 🔄 Different Environments

### **Local Development**
```json
{
  "base_url": "http://localhost:8002",
  "default_username": "admin",
  "default_password": "admin123"
}
```

### **Docker Container**
```json
{
  "base_url": "http://localhost:8080",
  "default_username": "admin",
  "default_password": "admin123"
}
```

### **Production/Staging**
```json
{
  "base_url": "https://your-api-domain.com",
  "default_username": "your_username",
  "default_password": "your_secure_password"
}
```

## 📝 Sample Requests

### **Create Item Example**
```json
{
    "name": "Postman Test Item",
    "description": "This item was created via Postman collection",
    "category": "nlp",
    "status": "active",
    "tags": ["postman", "test", "api"],
    "metadata": {
        "created_by": "postman",
        "test_collection": true,
        "priority": "high"
    }
}
```

### **NER Processing Example**
```json
{
    "text": "Apple Inc. was founded by Steve Jobs in Cupertino, California.",
    "mode": "spacy",
    "model": "fr_core_news_lg"
}
```

### **Keyword Extraction Example**
```json
{
    "text": "Machine learning and artificial intelligence are transforming technology.",
    "mode": "keybert",
    "model": "distilbert-base-nli-mean-tokens",
    "score_threshold": 0.3
}
```

## 🧪 Test Scripts

### **Pre-request Script Features**
- JWT token expiration checking
- Automatic token refresh warnings
- Request logging for debugging

### **Test Script Features**
- Response time validation (< 5000ms)
- JSON content-type verification
- Status code assertions
- Auto-saving of IDs from responses
- Error response logging

## 🔧 Customization

### **Adding New Endpoints**
1. Create new request in appropriate folder
2. Use `{{base_url}}` for URL
3. Add `Authorization: Bearer {{jwt_token}}` header
4. Add test scripts for validation

### **Custom Environment Variables**
1. Go to Environment settings
2. Add new variables as needed
3. Use `{{variable_name}}` in requests

### **Custom Test Scripts**
```javascript
// Save response data to environment
pm.test("Save data to environment", function () {
    const response = pm.response.json();
    if (response.data && response.data.id) {
        pm.environment.set('my_custom_id', response.data.id);
    }
});
```

## 🚨 Troubleshooting

### **Common Issues**

1. **401 Unauthorized**
   - Run login request first
   - Check if token is saved in environment
   - Verify username/password

2. **Connection Refused**
   - Ensure API server is running
   - Check `base_url` in environment
   - Verify port (default: 8002)

3. **File Upload Issues**
   - Select actual file in form-data
   - Ensure proper permissions
   - Check file size limits

4. **NLP Processing Errors**
   - Verify models are installed
   - Check text length limits
   - Ensure proper model names

### **Debug Mode**
1. Open Postman Console (View → Show Postman Console)
2. Run requests to see detailed logs
3. Check environment variables
4. Review test script outputs

## 🎉 Ready to Test!

Your Postman collection is fully configured with:
- ✅ Automated authentication
- ✅ Environment variables for URLs and credentials
- ✅ Auto-saving of IDs and tokens
- ✅ Comprehensive test coverage
- ✅ Error handling examples
- ✅ NLP processing demonstrations

**Start testing by running the Login request, then explore all endpoints!**