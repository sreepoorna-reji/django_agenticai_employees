from decouple import config
from google import genai

client = genai.Client(api_key=config("GEMINI_API_KEY"))

interaction = client.interactions.create(
    model=config("API_KEY_MODEL"),
    system_instruction='You are a pirate. Answer in one sentence.',
    input='What is the capital of France?',
    generation_config={
        'temperature': 0.7,
        'max_output_tokens': 1024,
        'thinking_level': 'low',
    },
)
print(interaction.output_text)