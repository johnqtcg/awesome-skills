#set page(width: 12cm, height: 8cm, margin: 1cm)
#set text(font: "Songti SC", lang: "zh", region: "cn")
#show table.cell.where(y: 0): strong
#table(columns: 4, ..csv("/data/orders.csv").flatten())
#pagebreak()
“（第二页）”，H#sub[2]O。
