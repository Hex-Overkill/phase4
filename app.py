from flask import Flask, render_template, request, flash, redirect, url_for, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename
from functools import wraps
import os
import json
from datetime import datetime
from PIL import Image

from models import db, User, Category, Product, Order
from config import Config

# -------------------------------------------------
# APP SETUP
# -------------------------------------------------
app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# -------------------------------------------------
# TEMPLATE FILTER
# -------------------------------------------------
@app.template_filter('from_json')
def from_json_filter(data):
    return json.loads(data) if data else []

# -------------------------------------------------
# LOGIN MANAGER
# -------------------------------------------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# -------------------------------------------------
# ADMIN DECORATOR
# -------------------------------------------------
def admin_required(f):
    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):
        if not current_user.is_admin:
            flash('Admin access required', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# -------------------------------------------------
# DATABASE & FOLDERS INITIALIZATION
# -------------------------------------------------
def initialize_database():
    with app.app_context():
        db.create_all()

        # Default categories
        default_categories = [
            {"name": "New Products", "is_special": True},
            {"name": "Hot Products", "is_special": True},
            {"name": "Phones", "is_special": False},
            {"name": "Laptops", "is_special": False},
        ]

        for cat_data in default_categories:
            if not Category.query.filter_by(name=cat_data["name"]).first():
                db.session.add(Category(**cat_data))
        
        # Create default admin if none exists
        if not User.query.filter_by(is_admin=True).first():
            admin = User(
                first_name="Admin",
                last_name="User",
                email="androreaper5@gmail.com",
                phone="00000000",
                is_admin=True,
                is_confirmed=True
            )
            admin.set_password("31210151")
            db.session.add(admin)
        
        db.session.commit()

# Initialize after app config
with app.app_context():
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'thumbnails'), exist_ok=True)
    initialize_database()

# -------------------------------------------------
# PUBLIC ROUTES
# -------------------------------------------------
@app.route('/')
def index():
    products = Product.query.filter_by(is_new=True).limit(8).all()
    hot_products = Product.query.filter_by(is_hot=True).limit(8).all()
    return render_template('index.html', products=products, hot_products=hot_products)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'danger')
            return render_template('register.html')

        user = User(
            first_name=request.form['first_name'],
            last_name=request.form['last_name'],
            email=email,
            phone=request.form['phone']
        )
        user.set_password(request.form['password'])
        db.session.add(user)
        db.session.commit()
        flash('Registration successful! Await admin confirmation.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form['email']).first()
        if user and user.check_password(request.form['password']):
            if not user.is_confirmed and not user.is_admin:
                flash('Account not confirmed by admin yet.', 'warning')
                return render_template('login.html')
            login_user(user)
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(url_for('dashboard'))
        flash('Invalid credentials', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/about')
def about():
    return render_template('about.html')

# -------------------------------------------------
# DASHBOARD
# -------------------------------------------------
@app.route('/dashboard')
@login_required
def dashboard():
    if not current_user.is_confirmed and not current_user.is_admin:
        flash('Account not confirmed by admin.', 'warning')
        return render_template('dashboard.html', unconfirmed=True)

    # Get search, category, sort, and page info
    query = request.args.get('q', '')
    category_id = request.args.get('category')
    sort = request.args.get('sort', 'newest')
    page = request.args.get('page', 1, type=int)  # current page
    per_page = 10  # show 10 items per page

    # Base query
    products_query = Product.query

    if query:
        products_query = products_query.filter(Product.name.contains(query))
    if category_id:
        products_query = products_query.filter(Product.category_id == int(category_id))
    
    # Sorting
    if sort == 'price_low':
        products_query = products_query.order_by(Product.price.asc())
    elif sort == 'price_high':
        products_query = products_query.order_by(Product.price.desc())
    else:
        products_query = products_query.order_by(Product.created_at.desc())

    # Pagination
    products = products_query.paginate(page=page, per_page=per_page, error_out=False)
    
    # Categories for filter sidebar
    categories = Category.query.filter_by(is_special=False).all()

    return render_template(
        'dashboard.html',
        products=products,
        categories=categories,
        query=query,
        category_id=category_id,
        sort=sort
    )
# -------------------------------------------------
# PRODUCT DETAIL
# -------------------------------------------------
@app.route('/product/<int:product_id>')
@login_required
def product_detail(product_id):
    if not current_user.is_confirmed and not current_user.is_admin:
        flash('Account not confirmed.', 'warning')
        return redirect(url_for('dashboard'))

    product = Product.query.get_or_404(product_id)
    photos = json.loads(product.photos) if product.photos else []
    related_products = Product.query.filter(Product.id != product.id).limit(4).all()

    return render_template('product.html', product=product, photos=photos, products=related_products)

# -------------------------------------------------
# USER ORDERS
# -------------------------------------------------
@app.route('/my_orders')
@login_required
def my_orders():
    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    return render_template('my_orders.html', orders=orders, datetime=datetime)

@app.route('/orders/cancel/<int:order_id>', methods=['POST'])
@login_required
def cancel_order(order_id):
    order = Order.query.get_or_404(order_id)

    # Only allow cancel if order belongs to the current user
    if order.user_id != current_user.id:
        flash("You can't cancel this order!", "error")
        return redirect(url_for('my_orders'))

    # Allow canceling confirmed orders
    if order.status not in ['pending', 'processing', 'confirmed']:
        flash("This order cannot be canceled!", "error")
        return redirect(url_for('my_orders'))

    # Optional: add a reason/status for confirmed cancellations
    order.status = 'canceled_by_user'
    db.session.commit()
    flash("Order canceled successfully!", "success")
    return redirect(url_for('my_orders'))
# -------------------------------------------------
# PLACE ORDER (Fixed duplicate)
# -------------------------------------------------
@app.route('/order/<int:product_id>', methods=['GET', 'POST'])
@login_required
def place_order(product_id):
    product = Product.query.get_or_404(product_id)

    if request.method == 'POST':
        location = request.form.get('location')
        if not location:
            flash('Delivery location is required.', 'danger')
            return redirect(request.url)

        # We can set delivery_date to None for now; admin will confirm later
        order = Order(
            user_id=current_user.id,
            product_id=product_id,
            quantity=1,
            item_price=product.price,
            transport_cost=0,
            total_price=product.price,
            delivery_date=None,  # admin will set this later
            delivery_location=location
        )
        db.session.add(order)
        db.session.commit()
        flash(f'Order placed successfully! Our team will call to confirm transportation charges.', 'success')
        return redirect(url_for('my_orders'))

    return render_template('order.html', product=product)

# -------------------------------------------------
# ADMIN DASHBOARD
# -------------------------------------------------
@app.route('/admin')
@admin_required
def admin_dashboard():
    stats = {
        'user_count': User.query.count(),
        'pending_users': User.query.filter_by(is_confirmed=False).count(),
        'product_count': Product.query.count(),
        'pending_orders': Order.query.filter_by(status='pending').count()
    }
    recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()
    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(5).all()
    
    return render_template('admin/dashboard.html', **stats, recent_users=recent_users, recent_orders=recent_orders)

@app.route('/admin/users')
@admin_required
def admin_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('admin/users.html', users=users)

@app.route('/admin/confirm/<int:user_id>')
@admin_required
def confirm_user(user_id):
    user = User.query.get_or_404(user_id)
    user.is_confirmed = True
    db.session.commit()
    flash(f'User {user.first_name} confirmed!', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/products')
@admin_required
def admin_products():
    products = Product.query.all()
    return render_template('admin/products.html', products=products)

@app.route('/admin/upload', methods=['GET', 'POST'])
@admin_required
def admin_upload():
    categories = Category.query.all()
    
    if request.method == 'POST':
        # Create product first to get ID
        product = Product(
            name=request.form['name'],
            price=float(request.form['price']),
            description=request.form['description'],
            category_id=int(request.form['category']),
            is_new='is_new' in request.form,
            is_hot='is_hot' in request.form
        )
        db.session.add(product)
        db.session.commit()

        # Handle file uploads
        files = request.files.getlist('photos')
        photo_filenames = []
        
        for i, file in enumerate(files[:4]):
            if file and file.filename:
                filename = secure_filename(f"{product.id}_{i}_{file.filename}")
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                photo_filenames.append(filename)
                
                # Generate thumbnail for first image
                if i == 0:
                    thumb_filename = f"thumb_{product.id}.jpg"
                    thumb_path = os.path.join(app.config['UPLOAD_FOLDER'], 'thumbnails', thumb_filename)
                    
                    try:
                        with Image.open(filepath) as img:
                            img.thumbnail(app.config['THUMBNAIL_SIZE'])
                            img.save(thumb_path, 'JPEG', quality=85)
                        product.thumbnail = f"thumbnails/{thumb_filename}"
                    except Exception as e:
                        print(f"Thumbnail error: {e}")

        product.photos = json.dumps(photo_filenames) if photo_filenames else None
        db.session.commit()
        
        flash(f'Product "{product.name}" uploaded!', 'success')
        return redirect(url_for('admin_products'))
    
    return render_template('admin/upload.html', categories=categories)

@app.route('/admin/product/edit/<int:product_id>', methods=['GET', 'POST'])
@admin_required
def admin_edit_product(product_id):
    product = Product.query.get_or_404(product_id)
    categories = Category.query.all()
    
    if request.method == 'POST':
        # Name
        product.name = request.form.get('name', '').strip()
        if not product.name:
            flash('Product name cannot be empty!', 'error')
            return redirect(url_for('admin_edit_product', product_id=product.id))

        # Price
        try:
            product.price = float(request.form['price'])
        except (ValueError, TypeError):
            flash('Invalid price!', 'error')
            return redirect(url_for('admin_edit_product', product_id=product.id))

        # Description
        product.description = request.form.get('description', '').strip()

        # Category
        try:
            product.category_id = int(request.form['category'])
        except (ValueError, TypeError):
            flash('Invalid category!', 'error')
            return redirect(url_for('admin_edit_product', product_id=product.id))
        
        if not Category.query.get(product.category_id):
            flash('Selected category does not exist!', 'error')
            return redirect(url_for('admin_edit_product', product_id=product.id))

        # Checkboxes
        product.is_new = 'is_new' in request.form
        product.is_hot = 'is_hot' in request.form

        db.session.commit()
        flash('Product updated!', 'success')
        return redirect(url_for('admin_products'))
    
    return render_template('admin/edit_product.html', product=product, categories=categories)

@app.route('/admin/product/delete/<int:product_id>', methods=['POST'])
@admin_required
def admin_delete_product(product_id):
    product = Product.query.get_or_404(product_id)

    # Check if any orders reference this product
    if product.orders:
        flash('Cannot delete product with existing orders!', 'error')
        return redirect(url_for('admin_products'))

    # Safe to delete
    db.session.delete(product)
    db.session.commit()
    flash('Product deleted!', 'danger')
    return redirect(url_for('admin_products'))

# -------------------------------------------------
# ADMIN ORDERS
# -------------------------------------------------
@app.route('/admin/orders')
@admin_required
def admin_orders():
    orders = Order.query.order_by(Order.created_at.desc()).all()

    pending_count = Order.query.filter_by(status='pending').count()
    confirmed_count = Order.query.filter_by(status='confirmed').count()

    return render_template(
        'admin/orders.html',
        orders=orders,
        pending_count=pending_count,
        confirmed_count=confirmed_count,
        now=datetime.now()  # ✅ THIS FIXES THE ERROR
    )

@app.route('/admin/confirm-order/<int:order_id>')
@admin_required
def admin_confirm_order(order_id):
    order = Order.query.get_or_404(order_id)
    if order.status == 'pending':
        order.status = 'confirmed'
        db.session.commit()
        flash(f'Order #{order.id} confirmed!', 'success')
    return redirect(url_for('admin_orders'))

@app.route('/admin/order/<int:order_id>/edit', methods=['GET', 'POST'])
@admin_required
def admin_edit_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if request.method == 'POST':
        order.transport_cost = float(request.form.get('transport_cost', 0))
        order.delivery_date = datetime.strptime(request.form['delivery_date'], '%Y-%m-%dT%H:%M')
        order.total_price = (order.item_price * order.quantity) + order.transport_cost
        db.session.commit()
        flash(f'Order #{order.id} updated!', 'success')
        return redirect(url_for('admin_orders'))
    
    return render_template('admin/edit_order.html', order=order)

# -------------------------------------------------
# API
# -------------------------------------------------
@app.route('/api/products')
@login_required
def api_products():
    if not current_user.is_confirmed and not current_user.is_admin:
        return jsonify({'error': 'Unauthorized'}), 403
    
    products = Product.query.limit(20).all()
    return jsonify([{
        'id': p.id,
        'name': p.name,
        'price': float(p.price),
        'thumbnail': url_for('static', filename=f"uploads/{p.thumbnail}", _external=False) if p.thumbnail else None,
        'category': p.category.name if p.category else None
    } for p in products])

if __name__ == '__main__':
    app.run(debug=True)