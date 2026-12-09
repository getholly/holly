from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from loguru import logger

from holly.holly.models import LLM


@login_required
@ensure_csrf_cookie
def get_dev_context(request):
    """
    Provides the context data needed by the Svelte development server.
    This endpoint is only for development purposes: it is restricted to
    authenticated users and returns 404 outside DEBUG so it cannot be used
    as an unauthenticated information-disclosure endpoint in production.

    Args:
        request: The HTTP request

    Returns:
        JsonResponse with context data
    """
    if not settings.DEBUG:
        return JsonResponse({"error": "Not found"}, status=404)

    logger.info("Serving context data for development")

    # Build the same context that would be passed to the template
    avatar_url = ""
    if hasattr(request.user, "socialaccount_set") and request.user.socialaccount_set.exists():
        social_account = request.user.socialaccount_set.first()
        if hasattr(social_account, "get_avatar_url"):
            avatar_url = social_account.get_avatar_url() or ""
    context = {
        "isAuthenticated": request.user.is_authenticated,
        "username": request.user.username if request.user.is_authenticated else "",
        "csrfToken": request.META.get("CSRF_COOKIE", ""),
        "email": request.user.email if request.user.is_authenticated else "",
        "repo": "flappy-bird",  # Default for development
        "url": "",  # Add default or logic as needed
        "avatarUrl": avatar_url,
    }

    # Add any other context data that might be provided in the view
    try:
        from holly.holly.views import HollyView

        view_instance = HollyView()
        view_instance.request = request
        additional_context = view_instance.get_context_data()
        # Update with any additional context from the view
        context.update({k: v for k, v in additional_context.items() if k not in ["view", "request"]})
    except (ImportError, AttributeError) as e:
        logger.warning(f"Could not get additional context from view: {e}")

    # Add available LLMs if that's part of your context
    try:
        available_llms = []
        for llm in LLM.objects.all():
            available_llms.append({"id": llm.id, "name": llm.name})
        context["available_llms"] = available_llms
    except (ImportError, AttributeError) as e:
        logger.warning(f"Could not get available LLMs: {e}")
        context["available_llms"] = []

    # Never log the full context: it contains the CSRF token.
    logger.info(f"Context data for user {request.user.id}: keys={sorted(context.keys())}")
    return JsonResponse(context)
