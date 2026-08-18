import os
import numpy as np
from groq import Groq


class EmbeddingService:
    """Generates embeddings using Groq API."""
    
    def __init__(self):
        self.client = Groq(api_key=os.getenv("GROQ_API_KEY") or "")
    
    def generate_embedding(self, text, model="mixedbread-embeddings/mxbai-embed-large-v1"):
        """
        Generate an embedding vector for the given text.
        
        Args:
            text: The text to embed
            model: The embedding model to use
            
        Returns:
            List of floats representing the embedding vector
        """
        try:
            response = self.client.embeddings.create(
                model=model,
                input=text,
            )
            
            if response.data and len(response.data) > 0:
                return response.data[0].embedding
            return None
            
        except Exception as e:
            print(f"Embedding generation error: {str(e)[:100]}")
            return None
    
    def generate_embeddings_batch(self, texts, model="mixedbread-embeddings/mxbai-embed-large-v1"):
        """
        Generate embeddings for a batch of texts.
        
        Args:
            texts: List of text strings to embed
            model: The embedding model to use
            
        Returns:
            List of embedding vectors
        """
        embeddings = []
        for text in texts:
            emb = self.generate_embedding(text, model=model)
            if emb:
                embeddings.append(emb)
            else:
                # Generate a dummy embedding if failed
                embeddings.append([0.0] * 768)
        
        return embeddings