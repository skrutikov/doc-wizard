# eli_rag 
curl http://localhost:5001/response -H "Content-Type: application/json" --request POST --data '{ "message": "Wie geht es dir heute?", "isFemaleVoice": true}'


# long text
# curl http://localhost:5001/response -H "Content-Type: application/json" --request POST --data '{ "message": " The quick brown fox jumps over the lazy dog near the idyllic riverbank, causing ripples in the waters mirrored surface.  In the silence of the ancient library, amidst the scent of old books, a whisper echoed: Preserve the knowledge, for it holds the key to the future."  , "isFemaleVoice": true}'


# ollama 
# curl http://10.249.3.9:11434/api/generate -d '{ "model": "gemma3:27b", "prompt": "How are you today?", "stream": false}'
