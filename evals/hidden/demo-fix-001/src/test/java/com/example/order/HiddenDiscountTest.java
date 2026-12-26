package com.example.order;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class HiddenDiscountTest {
    @Test
    void boundary() {
        OrderService s = new OrderService();
        assertEquals(99_999, s.discounted(99_999));
        assertEquals(90_000, s.discounted(100_000));
        assertEquals(90_000, s.total(100_000));
    }
}
