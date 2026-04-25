#!/bin/bash
# ARIA Voice Assistant — Quick Start Script
# Run this from the project root directory

echo ""
echo "  ╔══════════════════════════════════════╗"
echo "  ║   ARIA Voice Assistant — Starting    ║"
echo "  ╚══════════════════════════════════════╝"
echo ""

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is required. Install from https://python.org"
    exit 1
fi

# Create .env if not exists
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "📝 Created .env file — add your API keys there!"
fi

# Install dependencies
echo "📦 Installing dependencies..."
cd backend
pip install -r requirements.txt -q

echo ""
echo "🚀 Starting ARIA backend server..."
echo "   Frontend: http://localhost:8000"
echo "   API docs: http://localhost:8000/docs"
echo ""
echo "   Add your ANTHROPIC_API_KEY to .env for full AI chat!"
echo ""

uvicorn main:app --host 0.0.0.0 --port 8000 --reload
