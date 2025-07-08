# PARCE CBT Chatbot - WebSocket Server

A sophisticated WebSocket server implementation of a Cognitive Behavioral Therapy (CBT) chatbot powered by OpenAI's fine-tuned GPT model. PARCE provides real-time therapeutic conversations with personality analysis and user context awareness.

## Features

- **Real-time WebSocket Communication**: Instant messaging with low latency
- **Fine-tuned OpenAI GPT Integration**: Specialized CBT-focused AI model
- **Personality Analysis**: Dynamic personality trait tracking and analysis
- **User Context Management**: Persistent user profiles and session history
- **Health Integration**: FitHack API integration for user health data
- **Therapeutic Focus**: Exclusively focused on mental health and emotional wellbeing
- **Production Ready**: Containerized and cloud-deployable

## Architecture

- **Backend**: Python WebSocket server with asyncio
- **AI Model**: Fine-tuned GPT-4 for CBT conversations
- **Data Storage**: FitHack API for user profiles and session history
- **Personality Engine**: Real-time personality trait analysis and storage
- **Deployment**: Google Cloud Run with Docker containerization

## Prerequisites

- Python 3.11+
- OpenAI API key with access to fine-tuned model
- FitHack API access (DB_X_API_KEY)
- Google Cloud SDK (for deployment)
- Docker (optional, for local containerized testing)

## Environment Variables

Create a `.env` file in the root directory:

```bash
# Required API Keys
OPENAI_API_KEY=your_openai_api_key_here
DB_X_API_KEY=your_fithack_api_key_here

# Server Configuration (optional)
PORT=8080
HOST=0.0.0.0
```

## Local Development

### Setup

1. **Clone and setup environment**:

```bash
git clone <repository-url>
cd parce-backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. **Install dependencies**:

```bash
pip install -r requirements.txt
```

3. **Run the server**:

```bash
python main.py
```

### Local Testing

Connect to the WebSocket server at:

```
ws://localhost:8765
```

### Run locally in docker

```bash
docker build -t parce-backend .
docker run -it -p 8080:8080 --env-file .env --name parce-container parce-backend
```

If the container is running, you can view its logs with:

```bash
docker logs -f parce-container
```


## Google Cloud Run Deployment

### Prerequisites for Deployment

1. **Install Google Cloud SDK**:

```bash
# macOS
brew install google-cloud-sdk

# Or download from: https://cloud.google.com/sdk/docs/install
```

2. **Authenticate with Google Cloud**:

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

3. **Enable required APIs**:

```bash
gcloud services enable cloudbuild.googleapis.com
gcloud services enable run.googleapis.com
```

### Deployment Steps

1. **Set environment variables** (replace with your values):

```bash
export PROJECT_ID="your-gcp-project-id"
export SERVICE_NAME="parce-be"
export REGION="me-central1"  # or your preferred region
```

2. **Deploy to Cloud Run**:

```bash
# Deploy with environment variables
gcloud run deploy parce-be --source . --platform managed --region me-central1 --allow-unauthenticated --set-secrets=OPENAI_API_KEY=openai-api-key:latest,DB_X_API_KEY=DB-X-API-KEY:latest
```

### Update Existing Deployment

For subsequent deployments after code changes:

```bash
# Quick redeploy with existing configuration
gcloud run deploy $SERVICE_NAME \
  --source . \
  --region $REGION
```

### Managing Environment Variables

```bash
# Update environment variables without redeploying
gcloud run services update $SERVICE_NAME \
  --region $REGION \
  --set-env-vars "OPENAI_API_KEY=new_key,DB_X_API_KEY=new_key"

# View current configuration
gcloud run services describe $SERVICE_NAME --region $REGION
```

### Monitoring and Logs

```bash
# View logs
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=$SERVICE_NAME" --limit 50

# Real-time logs
gcloud logging tail "resource.type=cloud_run_revision AND resource.labels.service_name=$SERVICE_NAME"

# Get service URL
gcloud run services describe $SERVICE_NAME --region $REGION --format "value(status.url)"
```

## WebSocket API

### Connection

Connect to: `wss://your-service-url` (replace with your Cloud Run URL)

### Message Format

**Client to Server**:

```json
{
  "userId": "user_uuid",
  "sessionId": "session_uuid",
  "message": "User message text"
}
```

**Server to Client**:

```json
{
  "userId": "user_uuid",
  "sessionId": "session_uuid",
  "message": "Bot response",
  "userMessage": "Original user message",
  "type": "response|prompt|farewell|error"
}
```

### Special Commands

- `exit`, `quit`, `bye`, `thanks`: Gracefully ends conversation
- Empty messages: Prompts for input

## Features in Detail

### Personality Analysis

- Real-time personality trait extraction from conversations
- Confidence scoring and trait versioning
- Background processing to avoid conversation delays
- Intelligent trait updating based on significance thresholds

### User Context Integration

- Automatic user profile fetching from FitHack API
- Health condition and allergy awareness
- Language preference adaptation
- Session history continuity (last 30 messages)

### Therapeutic Approach

- CBT-focused conversation guidance
- Empathetic response generation
- Crisis intervention awareness
- Professional boundary maintenance

## Configuration Files

- **Dockerfile**: Container configuration for Cloud Run
- **.gcloudignore**: Files excluded from deployment
- **.dockerignore**: Files excluded from Docker builds
- **requirements.txt**: Python dependencies

## Security Considerations

- API keys stored as environment variables
- No sensitive data in version control
- HTTPS/WSS enforced in production
- Input validation and error handling
- Session isolation and data privacy

## Troubleshooting

### Common Deployment Issues

1. **Build failures**: Check `requirements.txt` and Python version compatibility
2. **Port issues**: Ensure PORT environment variable is set to 8080
3. **API key issues**: Verify environment variables are properly set
4. **Memory issues**: Adjust `--memory` flag in deployment command

### Local Development Issues

1. **Import errors**: Ensure all dependencies in `requirements.txt` are installed
2. **API connection**: Verify API keys in `.env` file
3. **WebSocket connection**: Check firewall and port availability

## Performance Optimization

- HTTP session pooling for external API calls
- Async processing for personality analysis
- Message history truncation (30 messages max)
- Background task processing
- Connection cleanup and resource management

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make changes and test locally
4. Update documentation if needed
5. Submit a pull request

## License

[Add your license information here]

---

**Last Updated**: [Current Date]
**Version**: 2.0 - Enhanced with personality analysis and Cloud Run deployment
