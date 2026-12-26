package com.example.stock;

/** 창고에 있는 상품 1개 */
public class Item {
    private final String name;
    private final int quantity;
    private final int minimum;

    public Item(String name, int quantity, int minimum) {
        if (quantity < 0 || minimum < 0) {
            throw new IllegalArgumentException("수량 오류: " + name);
        }
        this.name = name;
        this.quantity = quantity;
        this.minimum = minimum;
    }

    public String name() {
        return name;
    }

    public int quantity() {
        return quantity;
    }

    public int minimum() {
        return minimum;
    }
}
