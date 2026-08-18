import numpy as np
from django.db.models import Q


def cosine_similarity(vec_a, vec_b):
    """Calculate cosine similarity between two vectors."""
    if not vec_a or not vec_b:
        return 0.0
    
    a = np.array(vec_a, dtype=float)
    b = np.array(vec_b, dtype=float)
    
    if np.linalg.norm(a) == 0 or np.linalg.norm(b) == 0:
        return 0.0
    
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


class HistoricalRetriever:
    """Retrieves relevant historical messages using embeddings."""
    
    def __init__(self, message_queryset):
        self.message_queryset = message_queryset
    
    def get_relevant_messages(self, query_embedding, top_k=5, conversation=None):
        """
        Get historically relevant messages using embedding similarity.
        
        Args:
            query_embedding: Embedding vector of the current query
            top_k: Number of top messages to return
            conversation: Current conversation to exclude from results
            
        Returns:
            List of Message instances sorted by relevance
        """
        from chat.models import Message as MessageModel
        
        # Build queryset (exclude current conversation if provided)
        queryset = self.message_queryset.all()
        if conversation:
            queryset = queryset.exclude(conversation=conversation)
        
        # Get messages with embeddings
        messages_with_emb = queryset.filter(
            embedding__isnull=False
        )[:100]  # Limit for performance
        
        # Calculate similarity scores
        scored_messages = []
        for msg in messages_with_emb:
            if msg.embedding:
                similarity = cosine_similarity(
                    query_embedding, 
                    msg.embedding
                )
                scored_messages.append((msg, similarity))
        
        # Sort by similarity descending
        scored_messages.sort(key=lambda x: x[1], reverse=True)
        
        # Return top_k
        return [msg for msg, score in scored_messages[:top_k]]
    
    def get_relevant_messages_by_keywords(self, query_text, top_k=5, conversation=None):
        """
        Fallback keyword-based retrieval when embeddings aren't available.
        
        Args:
            query_text: The current user message text
            top_k: Number of top messages to return
            conversation: Current conversation to exclude from results
            
        Returns:
            List of Message instances
        """
        from chat.models import Message as MessageModel
        
        queryset = self.message_queryset.filter(
            role="user"
        )
        
        if conversation:
            queryset = queryset.exclude(conversation=conversation)
        
        # Simple keyword matching
        query_words = set(query_text.lower().split())
        
        scored_messages = []
        for msg in queryset[:200]:  # Limit for performance
            content_words = set(msg.content.lower().split())
            overlap = len(query_words & content_words)
            
            if overlap > 0:
                score = overlap / len(query_words) if query_words else 0
                scored_messages.append((msg, score))
        
        scored_messages.sort(key=lambda x: x[1], reverse=True)
        return [msg for msg, score in scored_messages[:top_k]]