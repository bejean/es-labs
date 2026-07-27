#!/bin/bash

echo "Installing Python requirements with thinc build fix..."

# Install build dependencies first
echo "Step 1: Installing build dependencies..."
pip install --upgrade pip setuptools wheel Cython

# Install numpy and other base dependencies that thinc needs
echo "Step 2: Installing base scientific dependencies..."
pip install numpy>=1.21.0 scipy

# Install thinc separately with specific version
echo "Step 3: Installing thinc separately..."
pip install "thinc>=8.1.0,<8.3.0" --no-build-isolation

# Install spacy without CUDA first (safer)
echo "Step 4: Installing spacy..."
pip install "spacy>=3.4.0,<3.8.0"

# Now install the rest of the requirements
echo "Step 5: Installing remaining requirements..."
pip install -r requirements.txt

echo "Installation complete!"
echo ""
echo "To start the REST API server:"
echo "python rest_api.py"
echo ""
echo "To start the Flask web interface:"
echo "python app.py"