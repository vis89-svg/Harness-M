import os
os.environ['GROQ_API_KEY'] = 'test_key'

import django
django.setup()

from conversations.models import Conversation
from chat.models import Message
from django.contrib.auth.models import User

# Create user
user, created = User.objects.get_or_create(username='testuser', defaults={'email': 'test@test.com'})
print(f'User: {user.username}')

# Create conversation
conv = Conversation.objects.create(user=user, title='Test Chat')
print(f'Conversation: {conv.title}')

# Save user message
msg = Message.objects.create(
    conversation=conv,
    user=user,
    role='user',
    content='Hello AI!'
)
print(f'User message: {msg.content}')

# Build context for Groq
groq_messages = []
groq_messages.append({'role': 'system', 'content': 'You are helpful'})
groq_messages.append({'role': 'user', 'content': 'Hello AI!'})

from services.providers.groq import GroqProvider
provider = GroqProvider()
try:
    response = provider.generate(groq_messages, model='openai/gpt-oss-20b')
    content = response['content'][:50]
    print(f'Groq response: {content}...')
    tc = response['token_count']
    print(f'Tokens: {tc}')
except Exception as e:
    print(f'Groq error (expected without real key): {str(e)[:100]}')