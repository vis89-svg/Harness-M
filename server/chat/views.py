from rest_framework import viewsets, permissions, status
from rest_framework.response import Response
from rest_framework.decorators import action
from django.http import StreamingHttpResponse
from .models import Message
from .serializers import MessageSerializer
from conversations.models import Conversation
from ai.models import AIService
from memory.services.service import MemoryService
from embedding.services.message_embedding import MessageEmbeddingService


class ChatViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]
    
    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        """List all messages in a conversation"""
        conversation = Conversation.objects.get(pk=pk, user=request.user)
        messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        return Response(MessageSerializer(messages, many=True).data)
    
    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        """Send a message and get AI response"""
        conversation = Conversation.objects.get(pk=pk, user=request.user)
        
        # Save user message
        user_message = Message.objects.create(
            conversation=conversation,
            user=request.user,
            role="user",
            content=request.data.get("content", ""),
            attached_name=self._resolve_attached_name(request),
        )
        
        # Generate and store embedding for the user message (Phase 10)
        MessageEmbeddingService().generate_and_store_embedding(user_message)
        
        # Extract and store memories from conversation (Phase 8)
        MemoryService().extract_from_conversation(conversation)
        
        # Build context using recent context + summary pattern
        ai_service = AIService()
        
        # Get AI response
        response = ai_service.generate(
            self._build_full_context(conversation, request.user, user_message),
            conversation=conversation,
            user=request.user,
            attached_file_id=request.data.get("file_id"),
        )
        
        # Save assistant response
        content = response.get("content") or ""
        if response.get("fallback_exhausted") or not content.strip():
            content = (
                "The AI provider is currently rate-limited or unavailable. "
                "Please try again in a moment."
            )
        assistant_message = Message.objects.create(
            conversation=conversation,
            user=request.user,
            role="assistant",
            content=content,
            model=response.get("model", "openai/gpt-oss-20b"),
            token_count=response.get("token_count", 0),
            table_headers=response.get("table_headers"),
            table_rows=response.get("table_rows"),
            download_url=response.get("download_url", ""),
        )
        
        # Generate embedding for assistant message (Phase 10)
        MessageEmbeddingService().generate_and_store_embedding(assistant_message)
        
        # Generate title after the first exchange (Phase 23)
        self._maybe_generate_title(conversation)
        
        # Periodically summarize long conversations (Phase 4)
        self._maybe_summarize_conversation(conversation)
        
        serializer = MessageSerializer(assistant_message)
        return Response(serializer.data)
    
    @action(detail=True, methods=["post"])
    def stream(self, request, pk=None):
        """Send a message and stream the AI response via Server-Sent Events"""
        import json
        
        conversation = Conversation.objects.get(pk=pk, user=request.user)
        content = request.data.get("content", "")
        model = request.data.get("model")
        attached_name = self._resolve_attached_name(request)
        
        # Save user message
        user_message = Message.objects.create(
            conversation=conversation,
            user=request.user,
            role="user",
            content=content,
            attached_name=attached_name,
        )
        
        # Generate and store embedding for the user message (Phase 10)
        MessageEmbeddingService().generate_and_store_embedding(user_message)
        
        # Extract and store memories from conversation (Phase 8)
        MemoryService().extract_from_conversation(conversation)
        
        ai_service = AIService()
        full_context = self._build_full_context(conversation, request.user, user_message)
        
        def event_stream():
            collected = []
            table_meta = None
            try:
                stream = ai_service.stream(
                    full_context, model=model, user=request.user,
                    attached_file_id=request.data.get("file_id"),
                )
                for chunk in stream:
                    meta = getattr(chunk, "meta", None)
                    if meta is not None:
                        table_meta = meta
                        continue
                    delta = getattr(chunk.choices[0].delta, "content", None) if getattr(chunk, "choices", None) else None
                    token = delta or ""
                    if token:
                        collected.append(token)
                        yield f"data: {json.dumps({'delta': token})}\n\n"
                
                content_full = "".join(collected)
                if not content_full.strip():
                    content_full = (
                        "The AI provider is currently rate-limited or "
                        "unavailable. Please try again in a moment."
                    )
                assistant_message = Message.objects.create(
                    conversation=conversation,
                    user=request.user,
                    role="assistant",
                    content=content_full,
                    model=model or "openai/gpt-oss-20b",
                    table_headers=table_meta.get("table_headers") if table_meta else None,
                    table_rows=table_meta.get("table_rows") if table_meta else None,
                    download_url=table_meta.get("download_url", "") if table_meta else "",
                )
                
                # Generate embedding for assistant message (Phase 10)
                MessageEmbeddingService().generate_and_store_embedding(assistant_message)
                
                # Generate title after the first exchange (Phase 23)
                self._maybe_generate_title(conversation)
                
                # Periodically summarize long conversations (Phase 4)
                self._maybe_summarize_conversation(conversation)
                
                yield f"data: {json.dumps({'done': True, 'message': MessageSerializer(assistant_message).data})}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
        
        return StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    
    def _resolve_attached_name(self, request):
        """Return the original filename of the attached file, or ''."""
        file_id = request.data.get("file_id")
        if not file_id:
            return ""
        try:
            from files.models import File
            file = File.objects.get(pk=file_id, user=request.user, deleted=False)
            return file.original_name
        except File.DoesNotExist:
            return ""

    def _build_full_context(self, conversation, user, user_message):
        """Build the combined context: history + memory + recent + current message."""
        ai_service = AIService()
        
        # Get relevant memories for current message (Phase 9)
        memory_context = ai_service.memory_service.get_memory_context(
            user=user,
            user_message=user_message.content,
            top_k=3
        )
        
        # Get relevant historical messages using embeddings (Phase 10)
        historical_context = MessageEmbeddingService().get_relevant_historical(
            query_text=user_message.content,
            top_k=3,
            conversation=conversation
        )
        
        # Format historical messages for AI context
        historical_messages = []
        for msg in historical_context:
            historical_messages.append({
                "role": msg.role,
                "content": msg.content
            })
        
        # Build base context
        context = ai_service.get_context(
            conversation=conversation,
            user=user,
            recent_count=10,
            include_summary=True,
            include_memories=False,  # Already handled above
            include_history=False,
            max_history_messages=20
        )
        
        # Combine: historical messages + memory context + recent messages + current user message
        full_context = historical_messages + memory_context + context
        
        # Add the current user message to context
        full_context.append({
            "role": "user",
            "content": user_message.content
        })
        
        return full_context
    
    @action(detail=True, methods=["post"])
    def regenerate(self, request, pk=None):
        """Regenerate the last assistant response in a conversation"""
        conversation = Conversation.objects.get(pk=pk, user=request.user)
        
        from services.regeneration.service import RegenerationService
        
        # Find the last user message and its assistant response
        messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        
        last_user_message = messages.filter(role="user").order_by("-created_at").first()
        last_assistant_message = messages.filter(role="assistant").order_by("-created_at").first()
        
        if not last_user_message or not last_assistant_message:
            return Response(
                {"error": "No exchange to regenerate"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        model = request.data.get("model")
        temperature = request.data.get("temperature")
        
        regeneration_service = RegenerationService(ai_service=AIService())
        result = regeneration_service.regenerate_response(
            conversation=conversation,
            original_user_message=last_user_message.content,
            original_assistant_message=last_assistant_message.content,
            model=model,
            temperature=temperature,
        )
        
        if not result.get("success"):
            return Response(
                {"error": result.get("error", "Regeneration failed")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        
        # Update the assistant message with the regenerated content
        last_assistant_message.content = result["regenerated_content"]
        last_assistant_message.model = result.get("model", last_assistant_message.model)
        last_assistant_message.token_count = result.get("token_count", 0)
        # Regeneration is a plain LLM call - clear any spreadsheet card
        last_assistant_message.table_headers = None
        last_assistant_message.table_rows = None
        last_assistant_message.download_url = ""
        last_assistant_message.save()
        
        return Response({
            "message": MessageSerializer(last_assistant_message).data,
            "regenerated": True,
        })
    
    @action(detail=True, methods=["post"])
    def edit(self, request, pk=None):
        """Edit a previous user message and regenerate from that point"""
        conversation = Conversation.objects.get(pk=pk, user=request.user)
        
        from services.editing.service import EditingService
        
        message_id = request.data.get("message_id")
        new_content = request.data.get("new_content")
        
        if not message_id or not new_content:
            return Response(
                {"error": "message_id and new_content are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        editing_service = EditingService(ai_service=AIService(), conversation_service=None)
        result = editing_service.edit_message(
            conversation=conversation,
            message_id=message_id,
            new_content=new_content,
            user_id=request.user.id,
        )
        
        if not result.get("success"):
            error = result.get("error", "Edit failed")
            code = (
                status.HTTP_404_NOT_FOUND
                if "not found" in error.lower()
                else status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            return Response({"error": error}, status=code)
        
        # Delete messages after the edited message and create a new assistant response
        edited_message = Message.objects.get(
            id=message_id, conversation=conversation, user=request.user
        )
        Message.objects.filter(
            conversation=conversation,
            created_at__gt=edited_message.created_at,
        ).delete()
        
        assistant_message = Message.objects.create(
            conversation=conversation,
            user=request.user,
            role="assistant",
            content=result["regenerated_response"],
            model=result.get("model", "openai/gpt-oss-20b"),
            token_count=result.get("token_count", 0),
        )
        
        MessageEmbeddingService().generate_and_store_embedding(assistant_message)
        
        return Response({
            "message": MessageSerializer(assistant_message).data,
            "edited": True,
        })
    
    def _maybe_generate_title(self, conversation):
        """Generate a title after the first exchange (Phase 23)"""
        if conversation.title != "New Chat":
            return
        
        from chat.models import Message
        
        messages = list(Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")[:8])
        
        if not messages:
            return
        
        message_dicts = [{"role": m.role, "content": m.content} for m in messages]
        
        try:
            ai_service = AIService()
            title = ai_service.generate_title(message_dicts)
            if title and title != "New Chat":
                conversation.title = title
                conversation.save()
        except Exception:
            pass
    
    def _maybe_summarize_conversation(self, conversation):
        """Summarize conversation if it gets too long (Phase 4)"""
        from chat.models import Message
        
        message_count = Message.objects.filter(
            conversation=conversation
        ).count()
        
        # Summarize if more than 50 messages
        if message_count > 50:
            messages = Message.objects.filter(
                conversation=conversation
            ).order_by("created_at")
            
            ai_service = AIService()
            summary = ai_service.summarize_conversation(messages=messages)
            
            # Store summary (in a real app, this would go to Supabase)
            # For now, we just acknowledge it
            print(f"Conversation summarized: {summary['topic']}")
    
    def _get_ai_response(self, conversation, user_content):
        """Call Groq API with conversation context"""
        from services.providers.groq import GroqProvider
        
        # Retrieve conversation history
        messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        
        # Build messages for Groq
        groq_messages = []
        for msg in messages:
            groq_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        
        # Add system prompt
        groq_messages.insert(0, {
            "role": "system",
            "content": (
                "You are a helpful AI assistant. Keep responses concise and "
                "relevant. Be honest about uncertainty. If you cannot verify "
                "that an entity exists (for example an unusual country, "
                "library, API, product, or person), do not describe it as "
                "factual - say you could not verify it and ask for context. "
                "Lack of verification is not proof that something does not "
                "exist. Never invent facts, names, numbers, or codes to make "
                "an answer look plausible."
            ),
        })
        
        # Call Groq
        provider = GroqProvider()
        response = provider.generate(groq_messages)
        
        return {
            "content": response["content"],
            "model": response.get("model", "openai/gpt-oss-20b"),
            "token_count": response.get("token_count", 0),
        }