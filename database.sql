-- Create enum type for unit choices
CREATE TYPE unit_type AS ENUM ('KG', 'GR', 'LT', 'ML', 'PC', 'BX', 'PK', 'BN', 'CT');

-- Create kitchen_markets table
CREATE TABLE kitchen_markets (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    contact VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Create kitchen_products table
CREATE TABLE kitchen_products (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    img VARCHAR(255),
    description TEXT,
    unit unit_type DEFAULT 'KG',
    min_quantity DECIMAL(10,2) DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);

-- Create debt_kitchens table
CREATE TABLE debt_kitchens (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    created_by INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    debt_usd DECIMAL(10,2) DEFAULT 0,
    debt_uzs DECIMAL(10,2) DEFAULT 0,
    paid_usd DECIMAL(10,2) DEFAULT 0,
    paid_uzs DECIMAL(10,2) DEFAULT 0,
    usd_rate DECIMAL(10,2),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Create debt_kitchen_items table
CREATE TABLE debt_kitchen_items (
    id SERIAL PRIMARY KEY,
    debt_kitchen_id INTEGER NOT NULL REFERENCES debt_kitchens(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES kitchen_products(id) ON DELETE CASCADE,
    market_id INTEGER NOT NULL REFERENCES kitchen_markets(id) ON DELETE CASCADE,
    debt_usd DECIMAL(10,2) DEFAULT 0,
    debt_uzs DECIMAL(10,2) DEFAULT 0
);

-- Create ware_house_debts table
CREATE TABLE ware_house_debts (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    created_by INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    debt_usd DECIMAL(10,2) DEFAULT 0,
    debt_uzs DECIMAL(10,2) DEFAULT 0,
    paid_usd DECIMAL(10,2) DEFAULT 0,
    paid_uzs DECIMAL(10,2) DEFAULT 0,
    usd_rate DECIMAL(10,2),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Create ware_house_debt_items table
CREATE TABLE ware_house_debt_items (
    id SERIAL PRIMARY KEY,
    debt_warehouse_id INTEGER NOT NULL REFERENCES ware_house_debts(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    market_id INTEGER NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    debt_usd DECIMAL(10,2) DEFAULT 0,
    debt_uzs DECIMAL(10,2) DEFAULT 0
);

-- Create triggers for updating updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Add triggers to all tables with updated_at column
CREATE TRIGGER update_kitchen_markets_updated_at
    BEFORE UPDATE ON kitchen_markets
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_kitchen_products_updated_at
    BEFORE UPDATE ON kitchen_products
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_debt_kitchens_updated_at
    BEFORE UPDATE ON debt_kitchens
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_ware_house_debts_updated_at
    BEFORE UPDATE ON ware_house_debts
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();



-- Create markets table
CREATE TABLE markets (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Add trigger for updating updated_at timestamp
CREATE TRIGGER update_markets_updated_at
    BEFORE UPDATE ON markets
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Set table owner
ALTER TABLE markets OWNER TO vizzano;


