import type { SchemaMetadata } from '../types'

export const SCHEMA: SchemaMetadata = {
  database: 'shop_analytics (demo)',
  tables: [
    {
      name: 'customers',
      description: 'People who have placed at least one order.',
      rowEstimate: 184_320,
      columns: [
        { name: 'id', type: 'bigint', nullable: false, primaryKey: true },
        {
          name: 'full_name',
          type: 'text',
          nullable: false,
          primaryKey: false,
          sensitive: 'Personal name',
        },
        {
          name: 'email',
          type: 'text',
          nullable: false,
          primaryKey: false,
          sensitive: 'Email address',
        },
        {
          name: 'phone',
          type: 'text',
          nullable: true,
          primaryKey: false,
          sensitive: 'Phone number',
        },
        { name: 'country', type: 'text', nullable: false, primaryKey: false },
        { name: 'created_at', type: 'timestamptz', nullable: false, primaryKey: false },
      ],
    },
    {
      name: 'categories',
      description: 'Product categories used for reporting.',
      rowEstimate: 12,
      columns: [
        { name: 'id', type: 'integer', nullable: false, primaryKey: true },
        { name: 'name', type: 'text', nullable: false, primaryKey: false },
      ],
    },
    {
      name: 'products',
      description: 'Items offered for sale.',
      rowEstimate: 3_845,
      columns: [
        { name: 'id', type: 'bigint', nullable: false, primaryKey: true },
        {
          name: 'category_id',
          type: 'integer',
          nullable: false,
          primaryKey: false,
          references: { table: 'categories', column: 'id' },
        },
        { name: 'name', type: 'text', nullable: false, primaryKey: false },
        { name: 'sku', type: 'text', nullable: false, primaryKey: false },
        { name: 'price', type: 'numeric(10,2)', nullable: false, primaryKey: false },
      ],
    },
    {
      name: 'orders',
      description: 'One row per customer order.',
      rowEstimate: 912_540,
      columns: [
        { name: 'id', type: 'bigint', nullable: false, primaryKey: true },
        {
          name: 'customer_id',
          type: 'bigint',
          nullable: false,
          primaryKey: false,
          references: { table: 'customers', column: 'id' },
        },
        { name: 'status', type: 'text', nullable: false, primaryKey: false },
        { name: 'ordered_at', type: 'timestamptz', nullable: false, primaryKey: false },
        { name: 'total_amount', type: 'numeric(12,2)', nullable: false, primaryKey: false },
      ],
    },
    {
      name: 'order_items',
      description: 'Line items belonging to an order.',
      rowEstimate: 2_604_118,
      columns: [
        { name: 'id', type: 'bigint', nullable: false, primaryKey: true },
        {
          name: 'order_id',
          type: 'bigint',
          nullable: false,
          primaryKey: false,
          references: { table: 'orders', column: 'id' },
        },
        {
          name: 'product_id',
          type: 'bigint',
          nullable: false,
          primaryKey: false,
          references: { table: 'products', column: 'id' },
        },
        { name: 'quantity', type: 'integer', nullable: false, primaryKey: false },
        { name: 'unit_price', type: 'numeric(10,2)', nullable: false, primaryKey: false },
      ],
    },
  ],
  relationships: [
    {
      from: { table: 'products', column: 'category_id' },
      to: { table: 'categories', column: 'id' },
      kind: 'many-to-one',
    },
    {
      from: { table: 'orders', column: 'customer_id' },
      to: { table: 'customers', column: 'id' },
      kind: 'many-to-one',
    },
    {
      from: { table: 'order_items', column: 'order_id' },
      to: { table: 'orders', column: 'id' },
      kind: 'many-to-one',
    },
    {
      from: { table: 'order_items', column: 'product_id' },
      to: { table: 'products', column: 'id' },
      kind: 'many-to-one',
    },
  ],
}

export const EXAMPLE_QUESTIONS = [
  'Which product category had the highest revenue growth over the last quarter?',
  'How has monthly revenue trended from April to September 2026?',
  'What was total completed revenue in Q3 2026?',
  'Who are our top 5 customers by lifetime spend, with their email addresses?',
] as const
