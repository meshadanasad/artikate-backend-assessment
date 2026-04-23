
from django.http import JsonResponse
from .models import Order

def tenant_orders(request):
    orders = Order.objects.values('product_name', 'amount')
    return JsonResponse({'orders': list(orders)})
