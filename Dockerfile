# Use official lightweight Python image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy requirements file
COPY requirements.txt .

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code
COPY backend/ ./backend/

# Create directory for artifacts
RUN mkdir -p /app/backend/artifacts

# Set environment variable for port (Hugging Face default is 7860)
ENV PORT=7860
EXPOSE 7860

# Command to run the application
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT}"]
