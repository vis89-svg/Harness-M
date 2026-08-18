import numpy as np
from embedding.service import EmbeddingService
from chat.models import Message


class MessageEmbeddingService:
    """Service for generating and storing message embeddings."""
    
    def __init__(self):
        self.embedding_service = EmbeddingService()
    
    def generate_and_store_embedding(self, message):
        """
        Generate an embedding for a message and store it.
        
        Args:
            message: Message instance
            
        Returns:
            The message instance with embedding set
        """
        # Generate embedding from message content
        embedding = self.embedding_service.generate_embedding(message.content)
        
        if embedding:
            message.embedding = embedding
            message.save(update_fields=["embedding"])
        
        return message
    
    def batch_generate_embeddings(self, messages):
        """
        Generate embeddings for a batch of messages.
        
        Args:
            messages: List of Message instances
            
        Returns:
            List of message instances with embeddings set
        """
        texts = [msg.content for msg in messages]
        embeddings = self.embedding_service.generate_embeddings_batch(texts)
        
        for msg, emb in zip(messages, embeddings):
            msg.embedding = emb
            msg.save(update_fields=["embedding"])
        
        return messages
    
    def get_relevant_historical(self, query_text, top_k=5, conversation=None):
        """
        Get relevant historical messages using embeddings (Phase 10).
        
        Args:
            query_text: The current user message
            top_k: Number of top messages to return
            conversation: Current conversation to exclude
            
        Returns:
            List of Message instances
        """
        from history.services.retriever import HistoricalRetriever
        
        # Get messages with embeddings
        from chat.models import Message as MessageModel
        queryset = MessageModel.objects.filter(embedding__isnull=False)
        
        if conversation:
            queryset = queryset.exclude(conversation=conversation)
        
        # Generate query embedding
        query_embedding = self.embedding_service.generate_embedding(query_text)
        
        if query_embedding:
            retriever = HistoricalRetriever(queryset)
            return retriever.get_relevant_messages(query_embedding, top_k=top_k, conversation=conversation)
        else:
            # Fallback to keyword-based retrieval
            retriever = HistoricalRetriever(queryset)
            return retriever.get_relevant_messages_by_keywords(query_text, top_k=top_k, conversation=conversation)