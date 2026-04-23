
from .models import Tenant, set_current_tenant, _current_tenant

class TenantMiddleware:
    """
    Extracts tenant from:
    1. HTTP_HOST subdomain (e.g. acme.example.com -> slug='acme')
    2. Authorization JWT header (sub-claim 'tenant_id') as fallback

    Sets tenant in ContextVar for the duration of the request.
    The token returned by set() is reset in process_response to clean up
    after the request, preventing tenant context leakage between requests
    in the same thread (though ContextVar avoids this issue in async).
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = self._set_tenant(request)
        response = self.get_response(request)
        # Reset the ContextVar to clean up
        if token is not None:
            _current_tenant.reset(token)
        return response

    def _set_tenant(self, request):
        # Strategy 1: subdomain
        host = request.get_host().split(':')[0]  # strip port
        parts = host.split('.')
        if len(parts) >= 3:
            subdomain = parts[0]
            try:
                tenant = Tenant.objects.get(subdomain=subdomain)
                return set_current_tenant(tenant)
            except Tenant.DoesNotExist:
                pass

        # Strategy 2: JWT Authorization header
        auth = request.META.get('HTTP_AUTHORIZATION', '')
        if auth.startswith('Bearer '):
            try:
                import jwt
                payload = jwt.decode(auth[7:], options={'verify_signature': False})
                tenant_id = payload.get('tenant_id')
                if tenant_id:
                    tenant = Tenant.objects.get(pk=tenant_id)
                    return set_current_tenant(tenant)
            except Exception:
                pass

        return None
