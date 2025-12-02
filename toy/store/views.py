from django.shortcuts import render,redirect,get_object_or_404
from store.models import *
import razorpay

from django.http import HttpResponse

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages

from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from .models import OrderItem, Order,CartItem


from store.models import Order, OrderItem
# Create your views here.
@login_required
def product_list(request):
    products = Product.objects.all()
    return render(request, 'product.html', {'products': products})


def register(request):
    if request.method == 'POST':
        username = request.POST['username']
        email    = request.POST['email']
        password = request.POST['password']
        confirm  = request.POST['confirm']

        if password != confirm:
            messages.error(request, "Passwords do not match.")
        elif User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists.")
        elif User.objects.filter(email=email).exists():
            messages.error(request, "Email already exists.")
        else:
            user = User.objects.create_user(username=username, email=email, password=password)
            login(request, user)
            return redirect('product_list')

    return render(request, 'register.html')



def user_login(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user     = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('product_list')
        else:
            messages.error(request, "Invalid username or password.")
    return render(request, 'login.html')

@login_required
def dashboard(request):
    return render(request, 'dashboard.html')

def user_logout(request):
    logout(request)
    return redirect('login')

@login_required
def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)

    cart = request.session.get('cart', {})

    if str(product_id) in cart:
        cart[str(product_id)] += 1
    else:
        cart[str(product_id)] = 1

    request.session['cart'] = cart
    return redirect('product_list')

@login_required
def cart_view(request):
    cart = request.session.get('cart', {})
    cart_items = []
    total_price = 0

    for product_id, quantity in cart.items():
        product = Product.objects.get(id=product_id)
        subtotal = product.price * quantity
        cart_items.append({
            'product': product,
            'quantity': quantity,
            'subtotal': subtotal
        })
        total_price += subtotal

    context = {
        'cart_items': cart_items,
        'total_price': total_price
    }
    return render(request, 'cart.html', context)

def checkout_success(request):
    return render(request, 'checkout_success.html')

@login_required
def remove_from_cart(request, product_id):
    cart = request.session.get('cart', {})
    if str(product_id) in cart:
        del cart[str(product_id)]
        request.session['cart'] = cart
    return redirect('cart_view')

@login_required
def clear_cart(request):
    request.session['cart'] = {}
    return redirect('cart_view')

@login_required
def increase_quantity(request, product_id):
    cart = request.session.get('cart', {})
    product_id = str(product_id)
    if product_id in cart:
        cart[product_id] += 1
    else:
        cart[product_id] = 1
    request.session['cart'] = cart
    return redirect('cart_view')



@login_required
def decrease_quantity(request, product_id):
    cart = request.session.get('cart', {})
    product_id = str(product_id)
    if product_id in cart:
        if cart[product_id] > 1:
            cart[product_id] -= 1
        else:
            del cart[product_id]  # If quantity is 1, remove it
        request.session['cart'] = cart
    return redirect('cart_view')




# views.py

import razorpay
from django.conf import settings
from django.shortcuts import render, redirect
from .models import Order, OrderItem
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponseBadRequest

@login_required
def checkout(request):
    cart = request.session.get('cart', {})
    if not cart:
        return redirect('cart_view')

    total = 0
    for product_id, qty in cart.items():
        product = Product.objects.get(id=product_id)
        subtotal = product.price * qty
        total += subtotal

    if total < 1:
        return render(request, 'checkout.html', {
            'error': "Minimum order value must be ₹1."
        })

    # Razorpay Order Creation
    client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
    razorpay_order = client.order.create({
        'amount': int(total * 100),  # in paise
        'currency': 'INR',
        'payment_capture': '1'
    })

    # Save local order (unpaid for now)
    order = Order.objects.create(
        user=request.user,
        total_price=total,
        razorpay_order_id=razorpay_order['id'],
        is_ordered=False  # Mark as false until payment success
    )

    for product_id, qty in cart.items():
        product = Product.objects.get(id=product_id)
        OrderItem.objects.create(order=order, product=product, quantity=qty)

    context = {
        'order': order,
        'razorpay_order_id': razorpay_order['id'],
        'razorpay_merchant_key': settings.RAZORPAY_KEY_ID,
        'amount': total,
        'currency': 'INR',
        'callback_url': '/payment-success/',
        'user': request.user
    }
    return render(request, 'checkout.html', context)



@csrf_exempt
def payment_success(request):
    if request.method == "POST":
        data = request.POST
        razorpay_order_id = data.get('razorpay_order_id')
        payment_id = data.get('razorpay_payment_id')

        try:
            order = Order.objects.get(razorpay_order_id=razorpay_order_id)
            order.payment_id = payment_id
            order.paid = True
            order.save()

            # Clear the user's cart
            CartItem.objects.filter(user=order.user).delete()

            return render(request, 'order_success.html', {'order': order})
        except Order.DoesNotExist:
            return HttpResponseBadRequest("Order not found")
    return HttpResponseBadRequest("Invalid request")

@csrf_exempt
def payment_success(request):
    if request.method == "POST":
        data = request.POST
        order_id = data.get('razorpay_order_id')
        payment_id = data.get('razorpay_payment_id')

        try:
            order = Order.objects.get(razorpay_order_id=order_id)
            order.payment_id = payment_id
            order.is_ordered = True
            order.save()

            # Clear cart
            request.session['cart'] = {}

            return HttpResponse("Payment recorded")  # AJAX expects some response
        except Order.DoesNotExist:
            return HttpResponseBadRequest("Invalid Order")
    
    # For redirect after success
    elif request.method == "GET" and request.GET.get('show') == "1":
        return render(request, "checkout_success.html")

    return HttpResponseBadRequest("Invalid request")

def order_success(request):
    return render(request,'order_success.html')