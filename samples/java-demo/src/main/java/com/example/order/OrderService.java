package com.example.order;

public class OrderService {
    static final long DISCOUNT_LIMIT = 100_000;
    static final long FREE_SHIPPING_LIMIT = 50_000;
    static final long SHIPPING_FEE = 3_000;

    /** 할인 적용 금액 */
    public long discounted(long amount) {
        if (amount < 0) {
            throw new IllegalArgumentException("금액 오류: " + amount);
        }
        if (amount > DISCOUNT_LIMIT) {
            return amount * 90 / 100;
        }
        return amount;
    }

    /** 배송비 포함 결제 금액 */
    public long total(long amount) {
        long price = discounted(amount);
        return price >= FREE_SHIPPING_LIMIT ? price : price + SHIPPING_FEE;
    }
}
