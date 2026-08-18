"""Basic tests for the AI chatbot application."""

from django.test import TestCase, Client
from django.contrib.auth.models import User
from conversations.models import Conversation
from chat.models import Message
from ai.models import AIService


class ConversationTest(TestCase):
    """Test conversation model and API."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass'
        )
        self.conversation = Conversation.objects.create(
            user=self.user,
            title="Test Chat"
        )
    
    def test_conversation_creation(self):
        """Test that a conversation can be created."""
        self.assertEqual(self.conversation.title, "Test Chat")
        self.assertEqual(self.conversation.user, self.user)
    
    def test_conversation_message_persistence(self):
        """Test that messages are persisted to a conversation."""
        message = Message.objects.create(
            conversation=self.conversation,
            user=self.user,
            role="user",
            content="Hello AI!"
        )
        self.assertEqual(message.content, "Hello AI!")
        self.assertEqual(message.role, "user")
        
        # Verify message is retrievable
        all_messages = Message.objects.filter(conversation=self.conversation)
        self.assertEqual(all_messages.count(), 1)
        self.assertEqual(all_messages[0], message)


class ChatTest(TestCase):
    """Test chat functionality."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='chatuser',
            email='chat@example.com',
            password='testpass'
        )
        self.conversation = Conversation.objects.create(
            user=self.user,
            title="Chat Test"
        )
    
    def test_message_creation(self):
        """Test that a user message can be created."""
        message = Message.objects.create(
            conversation=self.conversation,
            user=self.user,
            role="user",
            content="Test message"
        )
        self.assertEqual(message.content, "Test message")
        self.assertEqual(message.role, "user")
    
    def test_message_role_choices(self):
        """Test that message roles are valid."""
        valid_roles = ["system", "user", "assistant", "tool"]
        for role in valid_roles:
            msg = Message.objects.create(
                conversation=self.conversation,
                user=self.user,
                role=role,
                content=f"Test {role}"
            )
            self.assertEqual(msg.role, role)


class AIServiceTest(TestCase):
    """Test AI service functionality."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='aiuser',
            email='ai@example.com',
            password='testpass'
        )
        self.ai_service = AIService()
    
    def test_ai_service_initialization(self):
        """Test that AI service initializes correctly."""
        self.assertIsNotNone(self.ai_service.provider)
        self.assertIsNotNone(self.ai_service.classifier)
        self.assertIsNotNone(self.ai_service.memory_service)
    
    def test_classify_task(self):
        """Test task classification."""
        classification = self.ai_service.classify_task("Hello, how are you?")
        self.assertIn("task", classification)
        self.assertIn("complexity", classification)
    
    def test_should_use_tools(self):
        """Test tool usage detection."""
        result = self.ai_service.should_use_tools("Calculate 2+2")
        self.assertIn("use_tools", result)
    
    def test_get_context_limit(self):
        """Test context limit retrieval."""
        limit = self.ai_service.get_context_limit()
        self.assertIsInstance(limit, int)
        self.assertGreater(limit, 0)


class RateLimitTest(TestCase):
    """Test rate limiting functionality."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='rateuser',
            email='rate@example.com',
            password='testpass'
        )
    
    def test_rate_limit_config_exists(self):
        """Test that rate limit configuration exists."""
        from config.rate_limits import RATE_LIMITS
        self.assertIn("requests_per_minute", RATE_LIMITS)
        self.assertIn("requests_per_day", RATE_LIMITS)


class MemoryTest(TestCase):
    """Test memory functionality."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username='memoryuser',
            email='memory@example.com',
            password='testpass'
        )
    
    def test_memory_model_import(self):
        """Test that memory model can be imported."""
        from memory.models import Memory
        self.assertIsNotNone(Memory)