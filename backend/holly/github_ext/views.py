import time

from allauth.socialaccount.models import SocialAccount
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from loguru import logger

from holly.github_ext.github_apps import GitHubAppIntegration

# Removed: list_repositories - template-based view, functionality moved to SPA


@login_required
def install_github_app(request):
    """
    Redirect to GitHub App installation page.
    """
    # Check if user has a GitHub social account
    if not SocialAccount.objects.filter(user=request.user, provider="github").exists():
        return HttpResponseRedirect(reverse("socialaccount_connections"))

    # Generate state parameter to prevent CSRF
    state = str(int(time.time()))
    request.session["github_app_install_state"] = state

    # Build the installation URL
    github_app = GitHubAppIntegration()
    install_url = github_app.get_installation_url(state)

    return HttpResponseRedirect(install_url)


@csrf_exempt
@login_required
def github_app_callback(request):
    """
    Handle the GitHub App installation callback.
    """
    installation_id = request.GET.get("installation_id")
    state = request.GET.get("state")

    logger.info(f"github app callback: {installation_id=} - {state=}/{request.session.get('github_app_install_state')}")

    # Verify state to prevent CSRF
    if not state or state != request.session.get("github_app_install_state"):
        return HttpResponse("Invalid state parameter", status=400)

    if not installation_id:
        return HttpResponse("No installation ID provided", status=400)

    # Get the user's primary GitHub account
    from holly.users.github_models import GitHubAccountInstallation

    primary_account = request.user.get_primary_github_account()
    if not primary_account:
        return HttpResponse("GitHub account not connected", status=400)

    # Get installation info using GitHub App credentials
    github_app = GitHubAppIntegration()
    installation_info = github_app.get_installation_info(installation_id)

    # Fail closed and verify ownership: the app-wide credentials can see every
    # installation of the app, so without this check a user who learns a victim's
    # installation_id can attach it to their own account (see also the JSON API
    # callback in api/router.py).
    if not installation_info:
        logger.warning(f"Could not fetch installation info for {installation_id}; refusing to store unverified installation")
        return HttpResponse("Could not verify installation", status=400)

    account_login = (installation_info.get("account", {}).get("login") or "").lower()
    owned_logins = {(acct.github_login or "").lower() for acct in request.user.github_accounts.all()}
    if not account_login or account_login not in owned_logins:
        logger.warning(
            f"User {request.user.id} attempted to attach installation {installation_id} "
            f"owned by '{account_login}', which is not linked to their GitHub accounts"
        )
        return HttpResponse("Installation does not belong to your GitHub account", status=403)

    account_name = installation_info.get("account", {}).get("login", "")
    account_type = installation_info.get("account", {}).get("type", "").lower()
    permissions = installation_info.get("permissions", {})
    repository_selection = installation_info.get("repository_selection", "selected")

    GitHubAccountInstallation.objects.update_or_create(
        user_github_account=primary_account,
        installation_id=installation_id,
        defaults={
            "account_name": account_name,
            "account_type": account_type,
            "permissions": permissions,
            "repository_selection": repository_selection,
        },
    )

    # Success - redirect to frontend SPA with success indicator
    # Frontend should handle showing success message
    return HttpResponseRedirect("/")


# Removed: github_app_success - template-based view, functionality moved to SPA
# Removed: list_installations - template-based view, functionality moved to SPA
# Removed: get_repository_token - was returning a raw GitHub App installation
# token to browser JavaScript (XSS/log/referrer exposure) for an arbitrary
# owner/repo with no ownership check, and was itself broken (NameError:
# GitHubAppInstallation was never imported). No in-repo consumers existed;
# use server-side flows (mission service / GIT_ASKPASS) for authenticated ops.
