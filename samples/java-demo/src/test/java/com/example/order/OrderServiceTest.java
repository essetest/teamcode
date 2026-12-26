package com.example.order;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class OrderServiceTest {
    private final OrderService service = new OrderService();

    @Test
    void discountsLargeOrder() {
        assertEquals(180_000, service.discounted(200_000));
    }

    @Test
    void addsShippingFeeToSmallOrder() {
        assertEquals(13_000, service.total(10_000));
    }
}
