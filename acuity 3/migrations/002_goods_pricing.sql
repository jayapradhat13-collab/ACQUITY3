PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS goods_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    requires_expiry INTEGER NOT NULL DEFAULT 0 CHECK (requires_expiry IN (0, 1)),
    freshness_sensitive INTEGER NOT NULL DEFAULT 0 CHECK (freshness_sensitive IN (0, 1)),
    default_shelf_life_days INTEGER NOT NULL CHECK (default_shelf_life_days >= 0),
    markdown_start_ratio REAL NOT NULL CHECK (markdown_start_ratio BETWEEN 0 AND 1),
    hard_stop_at_expiry INTEGER NOT NULL DEFAULT 0 CHECK (hard_stop_at_expiry IN (0, 1))
);

CREATE TABLE IF NOT EXISTS user_goods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    goods_type_id INTEGER NOT NULL,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    category_name TEXT NOT NULL,
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    current_price REAL NOT NULL CHECK (current_price > 0),
    market_price REAL NOT NULL CHECK (market_price > 0),
    min_margin REAL NOT NULL CHECK (min_margin BETWEEN 0 AND 2),
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    manufacturing_date TEXT NOT NULL,
    expiry_date TEXT,
    storage_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_user_id, sku),
    FOREIGN KEY (owner_user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (goods_type_id) REFERENCES goods_types(id)
);

CREATE INDEX IF NOT EXISTS idx_user_goods_owner
ON user_goods(owner_user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS goods_competitor_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goods_id INTEGER NOT NULL,
    company_name TEXT NOT NULL,
    price REAL NOT NULL CHECK (price > 0),
    source_label TEXT NOT NULL DEFAULT 'Manual benchmark',
    observed_at TEXT NOT NULL,
    FOREIGN KEY (goods_id) REFERENCES user_goods(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_goods_competitors_goods_time
ON goods_competitor_prices(goods_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS goods_pricing_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goods_id INTEGER NOT NULL,
    recommended_price REAL NOT NULL CHECK (recommended_price > 0),
    floor_price REAL NOT NULL CHECK (floor_price > 0),
    market_price REAL NOT NULL CHECK (market_price > 0),
    freshness_score REAL NOT NULL CHECK (freshness_score BETWEEN 0 AND 1),
    days_to_expiry INTEGER,
    action_label TEXT NOT NULL,
    explanation TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (goods_id) REFERENCES user_goods(id) ON DELETE CASCADE
);

INSERT OR IGNORE INTO goods_types(
    code, name, description, requires_expiry, freshness_sensitive,
    default_shelf_life_days, markdown_start_ratio, hard_stop_at_expiry
) VALUES
('perishable', 'Perishable', 'Fresh foods and short-life goods such as produce, dairy, meat, seafood, bakery, flowers, and ready-to-eat meals.', 1, 1, 7, 0.70, 1),
('semi_perishable', 'Semi-perishable', 'Moderate shelf-life goods such as packaged snacks, grains, cosmetics, pet food, and pantry staples.', 1, 1, 90, 0.45, 0),
('non_perishable', 'Non-perishable', 'Shelf-stable goods such as electronics, apparel, tools, books, home goods, and sealed long-life products.', 0, 0, 365, 0.15, 0),
('regulated_expiry', 'Regulated expiry-sensitive', 'Goods where expiry and batch traceability matter strongly, such as medicines, supplements, baby formula, and safety stock.', 1, 1, 180, 0.65, 1),
('seasonal', 'Seasonal or trend-sensitive', 'Items whose market price drops as the selling window closes, such as festival stock, fashion drops, and event merchandise.', 0, 1, 45, 0.50, 0);
