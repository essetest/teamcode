package com.example.stock;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class StockLabelTest {
    private final StockLabel service = new StockLabel();

    @Test
    void showsShortage() {
        assertEquals("부족", service.label(new Item("볼펜", 3, 10)));
    }

    @Test
    void showsNormal() {
        assertEquals("공책 (20개) 정상", service.line(new Item("공책", 20, 10)));
    }
}
