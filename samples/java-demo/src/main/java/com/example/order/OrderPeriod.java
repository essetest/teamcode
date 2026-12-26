package com.example.order;

import java.time.LocalDate;
import java.time.temporal.ChronoUnit;

/** 주문 조회 기간 */
public class OrderPeriod {
    private final LocalDate start;
    private final LocalDate end;

    public OrderPeriod(LocalDate start, LocalDate end) {
        if (end.isBefore(start)) {
            throw new IllegalArgumentException("종료일이 시작일보다 빠름");
        }
        this.start = start;
        this.end = end;
    }

    public boolean contains(LocalDate day) {
        return !day.isBefore(start) && !day.isAfter(end);
    }

    /** 시작일·종료일 포함 일수 */
    public long days() {
        return ChronoUnit.DAYS.between(start, end) + 1;
    }
}
