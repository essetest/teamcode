package com.example.stock;

/** 화면에 표시할 재고 상태 문구 */
public class StockLabel {

    /** 최소 수량보다 적으면 부족, 그 밖에는 정상 */
    public String label(Item item) {
        if (item.quantity() < item.minimum()) {
            return "부족";
        }
        return "정상";
    }

    /** 목록 한 줄. 예: 볼펜 (3개) 부족 */
    public String line(Item item) {
        return item.name() + " (" + item.quantity() + "개) " + label(item);
    }
}
