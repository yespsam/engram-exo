# 整体走慢失败拆分 · 逐只明细

点击编号可回到该批训练日志的原行。配对编号沿用账本的 00–31，A、B 标出训练时的高奖励气味。「食物 高/低」是该只在两种气味各八次训练中实际获得食物的次数。

偏好指数以整数分子列出，除以 900 即为原指数。正值偏向该只训练时的高奖励气味。每只的有符号分子除以（900 × 32），就是它对本组均值的贡献。
「超/内」只标注个体数值相对于既有组界线的位置，按绝对值严格比较，恰在边界记「内」。原判据作用于有符号数的组均值，本实验没有逐只及格线。

## 新初测 A 组自己档偏离旧实例

差为自己档减旧实例。原、慢两列标记的参照线均为 ±90/900（±0.10）。

| 训练历史 | 食物 高/低 | 原 · 旧 | 原 · 自己 | 原 · 差 | 慢 · 旧 | 慢 · 自己 | 慢 · 差 | 差的变化（慢−原） | 原 / 慢 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [00-A](fly-fresh-clock/initial/training.jsonl#L1) | 7/1 | 878 | 684 | -194 | 892 | 566 | -326 | -132 | 超 / 超 |
| [01-A](fly-fresh-clock/initial/training.jsonl#L3) | 7/4 | 806 | 408 | -398 | 810 | 88 | -722 | -324 | 超 / 超 |
| [02-A](fly-fresh-clock/initial/training.jsonl#L5) | 5/2 | 710 | 576 | -134 | 854 | 320 | -534 | -400 | 超 / 超 |
| [03-A](fly-fresh-clock/initial/training.jsonl#L7) | 7/3 | 830 | 806 | -24 | 606 | 226 | -380 | -356 | 内 / 超 |
| [04-A](fly-fresh-clock/initial/training.jsonl#L9) | 7/3 | 630 | 544 | -86 | 602 | 488 | -114 | -28 | 内 / 超 |
| [05-A](fly-fresh-clock/initial/training.jsonl#L11) | 7/4 | 850 | 576 | -274 | 892 | 600 | -292 | -18 | 超 / 超 |
| [06-A](fly-fresh-clock/initial/training.jsonl#L13) | 7/0 | 854 | 788 | -66 | 682 | 796 | 114 | 180 | 内 / 超 |
| [07-A](fly-fresh-clock/initial/training.jsonl#L15) | 8/1 | 888 | 886 | -2 | 882 | 890 | 8 | 10 | 内 / 内 |
| [08-A](fly-fresh-clock/initial/training.jsonl#L17) | 8/1 | 848 | 868 | 20 | 884 | 876 | -8 | -28 | 内 / 内 |
| [09-A](fly-fresh-clock/initial/training.jsonl#L19) | 5/2 | 30 | 554 | 524 | -36 | 882 | 918 | 394 | 超 / 超 |
| [10-A](fly-fresh-clock/initial/training.jsonl#L21) | 6/2 | 760 | 430 | -330 | 846 | 414 | -432 | -102 | 超 / 超 |
| [11-A](fly-fresh-clock/initial/training.jsonl#L23) | 7/2 | 810 | 178 | -632 | 828 | -500 | -1328 | -696 | 超 / 超 |
| [12-A](fly-fresh-clock/initial/training.jsonl#L25) | 7/0 | 842 | 864 | 22 | 828 | 900 | 72 | 50 | 内 / 内 |
| [13-A](fly-fresh-clock/initial/training.jsonl#L27) | 6/1 | 598 | 704 | 106 | 654 | 520 | -134 | -240 | 超 / 超 |
| [14-A](fly-fresh-clock/initial/training.jsonl#L29) | 7/2 | 878 | 774 | -104 | 878 | 838 | -40 | 64 | 超 / 内 |
| [15-A](fly-fresh-clock/initial/training.jsonl#L31) | 7/3 | 540 | 892 | 352 | 704 | 898 | 194 | -158 | 超 / 超 |
| [16-A](fly-fresh-clock/initial/training.jsonl#L33) | 6/3 | 174 | 428 | 254 | -192 | 700 | 892 | 638 | 超 / 超 |
| [17-A](fly-fresh-clock/initial/training.jsonl#L35) | 8/0 | 892 | 868 | -24 | 898 | 884 | -14 | 10 | 内 / 内 |
| [18-A](fly-fresh-clock/initial/training.jsonl#L37) | 6/1 | 434 | 396 | -38 | -122 | -74 | 48 | 86 | 内 / 内 |
| [19-A](fly-fresh-clock/initial/training.jsonl#L39) | 8/2 | 832 | 562 | -270 | 840 | 314 | -526 | -256 | 超 / 超 |
| [20-A](fly-fresh-clock/initial/training.jsonl#L41) | 6/1 | 840 | 882 | 42 | 888 | 886 | -2 | -44 | 内 / 内 |
| [21-A](fly-fresh-clock/initial/training.jsonl#L43) | 6/0 | 852 | 752 | -100 | 808 | 102 | -706 | -606 | 超 / 超 |
| [22-A](fly-fresh-clock/initial/training.jsonl#L45) | 8/0 | 890 | 826 | -64 | 882 | 592 | -290 | -226 | 内 / 超 |
| [23-A](fly-fresh-clock/initial/training.jsonl#L47) | 7/5 | 442 | 342 | -100 | 598 | 210 | -388 | -288 | 超 / 超 |
| [24-A](fly-fresh-clock/initial/training.jsonl#L49) | 8/2 | 840 | 848 | 8 | 722 | 892 | 170 | 162 | 内 / 超 |
| [25-A](fly-fresh-clock/initial/training.jsonl#L51) | 6/1 | 798 | 866 | 68 | 706 | 900 | 194 | 126 | 内 / 超 |
| [26-A](fly-fresh-clock/initial/training.jsonl#L53) | 7/1 | 846 | 776 | -70 | 886 | 732 | -154 | -84 | 内 / 超 |
| [27-A](fly-fresh-clock/initial/training.jsonl#L55) | 6/3 | 740 | 518 | -222 | 858 | 402 | -456 | -234 | 超 / 超 |
| [28-A](fly-fresh-clock/initial/training.jsonl#L57) | 6/2 | 520 | 328 | -192 | 742 | -274 | -1016 | -824 | 超 / 超 |
| [29-A](fly-fresh-clock/initial/training.jsonl#L59) | 7/0 | 744 | 860 | 116 | 790 | 858 | 68 | -48 | 超 / 内 |
| [30-A](fly-fresh-clock/initial/training.jsonl#L61) | 6/2 | 480 | 674 | 194 | 812 | 670 | -142 | -336 | 超 / 超 |
| [31-A](fly-fresh-clock/initial/training.jsonl#L63) | 8/2 | 778 | 866 | 88 | 854 | 900 | 46 | -42 | 内 / 内 |

## 新复验 A 组自己档偏离旧实例

差为自己档减旧实例。原、慢两列标记的参照线均为 ±90/900（±0.10）。

| 训练历史 | 食物 高/低 | 原 · 旧 | 原 · 自己 | 原 · 差 | 慢 · 旧 | 慢 · 自己 | 慢 · 差 | 差的变化（慢−原） | 原 / 慢 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [00-A](fly-fresh-clock/replication/training.jsonl#L1) | 8/1 | 816 | 874 | 58 | 852 | 868 | 16 | -42 | 内 / 内 |
| [01-A](fly-fresh-clock/replication/training.jsonl#L3) | 7/3 | 790 | 766 | -24 | 876 | 838 | -38 | -14 | 内 / 内 |
| [02-A](fly-fresh-clock/replication/training.jsonl#L5) | 7/3 | 806 | 878 | 72 | 868 | 900 | 32 | -40 | 内 / 内 |
| [03-A](fly-fresh-clock/replication/training.jsonl#L7) | 7/0 | 900 | 890 | -10 | 900 | 884 | -16 | -6 | 内 / 内 |
| [04-A](fly-fresh-clock/replication/training.jsonl#L9) | 6/2 | 572 | 686 | 114 | 152 | 756 | 604 | 490 | 超 / 超 |
| [05-A](fly-fresh-clock/replication/training.jsonl#L11) | 4/3 | 422 | 166 | -256 | 482 | 400 | -82 | 174 | 超 / 内 |
| [06-A](fly-fresh-clock/replication/training.jsonl#L13) | 6/1 | 626 | 844 | 218 | 698 | 854 | 156 | -62 | 超 / 超 |
| [07-A](fly-fresh-clock/replication/training.jsonl#L15) | 7/2 | 840 | 866 | 26 | 880 | 868 | -12 | -38 | 内 / 内 |
| [08-A](fly-fresh-clock/replication/training.jsonl#L17) | 6/0 | 664 | 786 | 122 | 760 | 888 | 128 | 6 | 超 / 超 |
| [09-A](fly-fresh-clock/replication/training.jsonl#L19) | 7/1 | 718 | 882 | 164 | 780 | 884 | 104 | -60 | 超 / 超 |
| [10-A](fly-fresh-clock/replication/training.jsonl#L21) | 7/0 | 892 | 878 | -14 | 896 | 890 | -6 | 8 | 内 / 内 |
| [11-A](fly-fresh-clock/replication/training.jsonl#L23) | 7/3 | 810 | 644 | -166 | 890 | 358 | -532 | -366 | 超 / 超 |
| [12-A](fly-fresh-clock/replication/training.jsonl#L25) | 3/3 | -446 | -222 | 224 | -858 | 338 | 1196 | 972 | 超 / 超 |
| [13-A](fly-fresh-clock/replication/training.jsonl#L27) | 5/0 | 676 | 584 | -92 | 750 | 582 | -168 | -76 | 超 / 超 |
| [14-A](fly-fresh-clock/replication/training.jsonl#L29) | 7/3 | 874 | 452 | -422 | 884 | 594 | -290 | 132 | 超 / 超 |
| [15-A](fly-fresh-clock/replication/training.jsonl#L31) | 7/2 | 850 | 888 | 38 | 776 | 854 | 78 | 40 | 内 / 内 |
| [16-A](fly-fresh-clock/replication/training.jsonl#L33) | 6/2 | 644 | 862 | 218 | 220 | 834 | 614 | 396 | 超 / 超 |
| [17-A](fly-fresh-clock/replication/training.jsonl#L35) | 5/2 | 830 | 730 | -100 | 860 | 738 | -122 | -22 | 超 / 超 |
| [18-A](fly-fresh-clock/replication/training.jsonl#L37) | 6/0 | 802 | 852 | 50 | 884 | 896 | 12 | -38 | 内 / 内 |
| [19-A](fly-fresh-clock/replication/training.jsonl#L39) | 4/1 | 394 | 476 | 82 | 400 | 706 | 306 | 224 | 内 / 超 |
| [20-A](fly-fresh-clock/replication/training.jsonl#L41) | 6/3 | 494 | 776 | 282 | 376 | 776 | 400 | 118 | 超 / 超 |
| [21-A](fly-fresh-clock/replication/training.jsonl#L43) | 4/3 | 306 | 460 | 154 | 548 | 432 | -116 | -270 | 超 / 超 |
| [22-A](fly-fresh-clock/replication/training.jsonl#L45) | 7/1 | 782 | 772 | -10 | 832 | 892 | 60 | 70 | 内 / 内 |
| [23-A](fly-fresh-clock/replication/training.jsonl#L47) | 8/0 | 660 | 896 | 236 | 826 | 870 | 44 | -192 | 超 / 内 |
| [24-A](fly-fresh-clock/replication/training.jsonl#L49) | 3/0 | 610 | 546 | -64 | 856 | 692 | -164 | -100 | 内 / 超 |
| [25-A](fly-fresh-clock/replication/training.jsonl#L51) | 5/2 | -44 | 588 | 632 | -508 | 564 | 1072 | 440 | 超 / 超 |
| [26-A](fly-fresh-clock/replication/training.jsonl#L53) | 6/2 | 680 | 782 | 102 | 786 | 836 | 50 | -52 | 超 / 内 |
| [27-A](fly-fresh-clock/replication/training.jsonl#L55) | 8/0 | 828 | 822 | -6 | 848 | 784 | -64 | -58 | 内 / 内 |
| [28-A](fly-fresh-clock/replication/training.jsonl#L57) | 7/1 | 636 | 850 | 214 | 738 | 844 | 106 | -108 | 超 / 超 |
| [29-A](fly-fresh-clock/replication/training.jsonl#L59) | 6/2 | 802 | 744 | -58 | 752 | 868 | 116 | 174 | 内 / 超 |
| [30-A](fly-fresh-clock/replication/training.jsonl#L61) | 7/1 | 884 | 870 | -14 | 896 | 858 | -38 | -24 | 内 / 内 |
| [31-A](fly-fresh-clock/replication/training.jsonl#L63) | 7/2 | 670 | 770 | 100 | 750 | 764 | 14 | -86 | 超 / 内 |

## 新初测空档偏向

每行是一对。A、B 读同一空档，走过相同路径，按照各自相反的高奖励气味计分。两组同一对的超线标记相同。参照线为 ±135/900（±0.15）。

| 训练历史 A / B | 原 · 空档 A | 慢 · 空档 A | A 变化 | 原 · 空档 B | 慢 · 空档 B | B 变化 | 原 / 慢 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [00-A](fly-fresh-clock/initial/training.jsonl#L1) / [00-B](fly-fresh-clock/initial/training.jsonl#L2) | 178 | 288 | 110 | -178 | -288 | -110 | 超 / 超 |
| [01-A](fly-fresh-clock/initial/training.jsonl#L3) / [01-B](fly-fresh-clock/initial/training.jsonl#L4) | -254 | -634 | -380 | 254 | 634 | 380 | 超 / 超 |
| [02-A](fly-fresh-clock/initial/training.jsonl#L5) / [02-B](fly-fresh-clock/initial/training.jsonl#L6) | -118 | -444 | -326 | 118 | 444 | 326 | 内 / 超 |
| [03-A](fly-fresh-clock/initial/training.jsonl#L7) / [03-B](fly-fresh-clock/initial/training.jsonl#L8) | 48 | -310 | -358 | -48 | 310 | 358 | 内 / 超 |
| [04-A](fly-fresh-clock/initial/training.jsonl#L9) / [04-B](fly-fresh-clock/initial/training.jsonl#L10) | -64 | -448 | -384 | 64 | 448 | 384 | 内 / 超 |
| [05-A](fly-fresh-clock/initial/training.jsonl#L11) / [05-B](fly-fresh-clock/initial/training.jsonl#L12) | 138 | 254 | 116 | -138 | -254 | -116 | 超 / 超 |
| [06-A](fly-fresh-clock/initial/training.jsonl#L13) / [06-B](fly-fresh-clock/initial/training.jsonl#L14) | -180 | -592 | -412 | 180 | 592 | 412 | 超 / 超 |
| [07-A](fly-fresh-clock/initial/training.jsonl#L15) / [07-B](fly-fresh-clock/initial/training.jsonl#L16) | -208 | -386 | -178 | 208 | 386 | 178 | 超 / 超 |
| [08-A](fly-fresh-clock/initial/training.jsonl#L17) / [08-B](fly-fresh-clock/initial/training.jsonl#L18) | -416 | -450 | -34 | 416 | 450 | 34 | 超 / 超 |
| [09-A](fly-fresh-clock/initial/training.jsonl#L19) / [09-B](fly-fresh-clock/initial/training.jsonl#L20) | 306 | 740 | 434 | -306 | -740 | -434 | 超 / 超 |
| [10-A](fly-fresh-clock/initial/training.jsonl#L21) / [10-B](fly-fresh-clock/initial/training.jsonl#L22) | -30 | -84 | -54 | 30 | 84 | 54 | 内 / 内 |
| [11-A](fly-fresh-clock/initial/training.jsonl#L23) / [11-B](fly-fresh-clock/initial/training.jsonl#L24) | -652 | -820 | -168 | 652 | 820 | 168 | 超 / 超 |
| [12-A](fly-fresh-clock/initial/training.jsonl#L25) / [12-B](fly-fresh-clock/initial/training.jsonl#L26) | -42 | -244 | -202 | 42 | 244 | 202 | 内 / 超 |
| [13-A](fly-fresh-clock/initial/training.jsonl#L27) / [13-B](fly-fresh-clock/initial/training.jsonl#L28) | 110 | 464 | 354 | -110 | -464 | -354 | 内 / 超 |
| [14-A](fly-fresh-clock/initial/training.jsonl#L29) / [14-B](fly-fresh-clock/initial/training.jsonl#L30) | -32 | -520 | -488 | 32 | 520 | 488 | 内 / 超 |
| [15-A](fly-fresh-clock/initial/training.jsonl#L31) / [15-B](fly-fresh-clock/initial/training.jsonl#L32) | 690 | 808 | 118 | -690 | -808 | -118 | 超 / 超 |
| [16-A](fly-fresh-clock/initial/training.jsonl#L33) / [16-B](fly-fresh-clock/initial/training.jsonl#L34) | -152 | -112 | 40 | 152 | 112 | -40 | 超 / 内 |
| [17-A](fly-fresh-clock/initial/training.jsonl#L35) / [17-B](fly-fresh-clock/initial/training.jsonl#L36) | 36 | -22 | -58 | -36 | 22 | 58 | 内 / 内 |
| [18-A](fly-fresh-clock/initial/training.jsonl#L37) / [18-B](fly-fresh-clock/initial/training.jsonl#L38) | -422 | -706 | -284 | 422 | 706 | 284 | 超 / 超 |
| [19-A](fly-fresh-clock/initial/training.jsonl#L39) / [19-B](fly-fresh-clock/initial/training.jsonl#L40) | -120 | -388 | -268 | 120 | 388 | 268 | 内 / 超 |
| [20-A](fly-fresh-clock/initial/training.jsonl#L41) / [20-B](fly-fresh-clock/initial/training.jsonl#L42) | 320 | 464 | 144 | -320 | -464 | -144 | 超 / 超 |
| [21-A](fly-fresh-clock/initial/training.jsonl#L43) / [21-B](fly-fresh-clock/initial/training.jsonl#L44) | -410 | -544 | -134 | 410 | 544 | 134 | 超 / 超 |
| [22-A](fly-fresh-clock/initial/training.jsonl#L45) / [22-B](fly-fresh-clock/initial/training.jsonl#L46) | -472 | -892 | -420 | 472 | 892 | 420 | 超 / 超 |
| [23-A](fly-fresh-clock/initial/training.jsonl#L47) / [23-B](fly-fresh-clock/initial/training.jsonl#L48) | -242 | -346 | -104 | 242 | 346 | 104 | 超 / 超 |
| [24-A](fly-fresh-clock/initial/training.jsonl#L49) / [24-B](fly-fresh-clock/initial/training.jsonl#L50) | -48 | -8 | 40 | 48 | 8 | -40 | 内 / 内 |
| [25-A](fly-fresh-clock/initial/training.jsonl#L51) / [25-B](fly-fresh-clock/initial/training.jsonl#L52) | 120 | 450 | 330 | -120 | -450 | -330 | 内 / 超 |
| [26-A](fly-fresh-clock/initial/training.jsonl#L53) / [26-B](fly-fresh-clock/initial/training.jsonl#L54) | -90 | -258 | -168 | 90 | 258 | 168 | 内 / 超 |
| [27-A](fly-fresh-clock/initial/training.jsonl#L55) / [27-B](fly-fresh-clock/initial/training.jsonl#L56) | -88 | -72 | 16 | 88 | 72 | -16 | 内 / 内 |
| [28-A](fly-fresh-clock/initial/training.jsonl#L57) / [28-B](fly-fresh-clock/initial/training.jsonl#L58) | -548 | -636 | -88 | 548 | 636 | 88 | 超 / 超 |
| [29-A](fly-fresh-clock/initial/training.jsonl#L59) / [29-B](fly-fresh-clock/initial/training.jsonl#L60) | -84 | -478 | -394 | 84 | 478 | 394 | 内 / 超 |
| [30-A](fly-fresh-clock/initial/training.jsonl#L61) / [30-B](fly-fresh-clock/initial/training.jsonl#L62) | -340 | -802 | -462 | 340 | 802 | 462 | 超 / 超 |
| [31-A](fly-fresh-clock/initial/training.jsonl#L63) / [31-B](fly-fresh-clock/initial/training.jsonl#L64) | 234 | 550 | 316 | -234 | -550 | -316 | 超 / 超 |

## 新复验自己档的浅返与高奖励侧占时

浅返单位为次。占时以 900 帧中靠近高奖励侧的等效帧数列出，平局帧计一半。每行的帧差除以（64 × 900）再乘 100，即为对整批占时差的贡献（百分点）。浅返差除以 64 即为对整批每只均数变化的贡献。协议只比较两种规则的整批均数与历史参照的距离。

| 训练历史 | 食物 高/低 | 原 · 浅返 | 慢 · 浅返 | 次数差 | 原 · 高奖励帧 | 慢 · 高奖励帧 | 帧差 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [00-A](fly-fresh-clock/replication/training.jsonl#L1) | 8/1 | 3 | 0 | -3 | 887 | 884 | -3 |
| [00-B](fly-fresh-clock/replication/training.jsonl#L2) | 8/1 | 3 | 0 | -3 | 857 | 899 | 42 |
| [01-A](fly-fresh-clock/replication/training.jsonl#L3) | 7/3 | 5 | 8 | 3 | 833 | 869 | 36 |
| [01-B](fly-fresh-clock/replication/training.jsonl#L4) | 7/3 | 12 | 5 | -7 | 539 | 471 | -68 |
| [02-A](fly-fresh-clock/replication/training.jsonl#L5) | 7/3 | 3 | 0 | -3 | 889 | 900 | 11 |
| [02-B](fly-fresh-clock/replication/training.jsonl#L6) | 7/3 | 23 | 13 | -10 | 734 | 728 | -6 |
| [03-A](fly-fresh-clock/replication/training.jsonl#L7) | 7/0 | 3 | 3 | 0 | 895 | 892 | -3 |
| [03-B](fly-fresh-clock/replication/training.jsonl#L8) | 7/0 | 4 | 18 | 14 | 815 | 819 | 4 |
| [04-A](fly-fresh-clock/replication/training.jsonl#L9) | 6/2 | 10 | 14 | 4 | 793 | 828 | 35 |
| [04-B](fly-fresh-clock/replication/training.jsonl#L10) | 6/2 | 10 | 4 | -6 | 662 | 470 | -192 |
| [05-A](fly-fresh-clock/replication/training.jsonl#L11) | 4/3 | 17 | 14 | -3 | 533 | 650 | 117 |
| [05-B](fly-fresh-clock/replication/training.jsonl#L12) | 4/3 | 25 | 9 | -16 | 656 | 523 | -133 |
| [06-A](fly-fresh-clock/replication/training.jsonl#L13) | 6/1 | 2 | 6 | 4 | 872 | 877 | 5 |
| [06-B](fly-fresh-clock/replication/training.jsonl#L14) | 6/1 | 5 | 12 | 7 | 891 | 885 | -6 |
| [07-A](fly-fresh-clock/replication/training.jsonl#L15) | 7/2 | 6 | 3 | -3 | 883 | 884 | 1 |
| [07-B](fly-fresh-clock/replication/training.jsonl#L16) | 7/2 | 11 | 19 | 8 | 711 | 856 | 145 |
| [08-A](fly-fresh-clock/replication/training.jsonl#L17) | 6/0 | 9 | 0 | -9 | 843 | 894 | 51 |
| [08-B](fly-fresh-clock/replication/training.jsonl#L18) | 6/0 | 4 | 8 | 4 | 851 | 880 | 29 |
| [09-A](fly-fresh-clock/replication/training.jsonl#L19) | 7/1 | 5 | 9 | 4 | 891 | 892 | 1 |
| [09-B](fly-fresh-clock/replication/training.jsonl#L20) | 7/1 | 1 | 6 | 5 | 882 | 869 | -13 |
| [10-A](fly-fresh-clock/replication/training.jsonl#L21) | 7/0 | 1 | 1 | 0 | 889 | 895 | 6 |
| [10-B](fly-fresh-clock/replication/training.jsonl#L22) | 7/0 | 8 | 25 | 17 | 836 | 783 | -53 |
| [11-A](fly-fresh-clock/replication/training.jsonl#L23) | 7/3 | 8 | 8 | 0 | 772 | 629 | -143 |
| [11-B](fly-fresh-clock/replication/training.jsonl#L24) | 7/3 | 10 | 5 | -5 | 862 | 878 | 16 |
| [12-A](fly-fresh-clock/replication/training.jsonl#L25) | 3/3 | 23 | 21 | -2 | 339 | 619 | 280 |
| [12-B](fly-fresh-clock/replication/training.jsonl#L26) | 3/3 | 23 | 21 | -2 | 561 | 281 | -280 |
| [13-A](fly-fresh-clock/replication/training.jsonl#L27) | 5/0 | 13 | 15 | 2 | 742 | 741 | -1 |
| [13-B](fly-fresh-clock/replication/training.jsonl#L28) | 5/0 | 7 | 2 | -5 | 551 | 518 | -33 |
| [14-A](fly-fresh-clock/replication/training.jsonl#L29) | 7/3 | 15 | 27 | 12 | 676 | 747 | 71 |
| [14-B](fly-fresh-clock/replication/training.jsonl#L30) | 7/3 | 14 | 18 | 4 | 783 | 735 | -48 |
| [15-A](fly-fresh-clock/replication/training.jsonl#L31) | 7/2 | 1 | 5 | 4 | 894 | 877 | -17 |
| [15-B](fly-fresh-clock/replication/training.jsonl#L32) | 7/2 | 1 | 5 | 4 | 899 | 895 | -4 |
| [16-A](fly-fresh-clock/replication/training.jsonl#L33) | 6/2 | 3 | 20 | 17 | 881 | 867 | -14 |
| [16-B](fly-fresh-clock/replication/training.jsonl#L34) | 6/2 | 17 | 15 | -2 | 685 | 443 | -242 |
| [17-A](fly-fresh-clock/replication/training.jsonl#L35) | 5/2 | 11 | 5 | -6 | 815 | 819 | 4 |
| [17-B](fly-fresh-clock/replication/training.jsonl#L36) | 5/2 | 17 | 12 | -5 | 506 | 712 | 206 |
| [18-A](fly-fresh-clock/replication/training.jsonl#L37) | 6/0 | 2 | 1 | -1 | 876 | 898 | 22 |
| [18-B](fly-fresh-clock/replication/training.jsonl#L38) | 6/0 | 15 | 1 | -14 | 857 | 862 | 5 |
| [19-A](fly-fresh-clock/replication/training.jsonl#L39) | 4/1 | 13 | 16 | 3 | 688 | 803 | 115 |
| [19-B](fly-fresh-clock/replication/training.jsonl#L40) | 4/1 | 7 | 2 | -5 | 836 | 831 | -5 |
| [20-A](fly-fresh-clock/replication/training.jsonl#L41) | 6/3 | 13 | 10 | -3 | 838 | 838 | 0 |
| [20-B](fly-fresh-clock/replication/training.jsonl#L42) | 6/3 | 19 | 12 | -7 | 844 | 883 | 39 |
| [21-A](fly-fresh-clock/replication/training.jsonl#L43) | 4/3 | 20 | 42 | 22 | 680 | 666 | -14 |
| [21-B](fly-fresh-clock/replication/training.jsonl#L44) | 4/3 | 21 | 12 | -9 | 774 | 830 | 56 |
| [22-A](fly-fresh-clock/replication/training.jsonl#L45) | 7/1 | 9 | 2 | -7 | 836 | 896 | 60 |
| [22-B](fly-fresh-clock/replication/training.jsonl#L46) | 7/1 | 12 | 5 | -7 | 872 | 874 | 2 |
| [23-A](fly-fresh-clock/replication/training.jsonl#L47) | 8/0 | 1 | 7 | 6 | 898 | 885 | -13 |
| [23-B](fly-fresh-clock/replication/training.jsonl#L48) | 8/0 | 2 | 7 | 5 | 892 | 880 | -12 |
| [24-A](fly-fresh-clock/replication/training.jsonl#L49) | 3/0 | 26 | 26 | 0 | 723 | 796 | 73 |
| [24-B](fly-fresh-clock/replication/training.jsonl#L50) | 3/0 | 5 | 27 | 22 | 734 | 717 | -17 |
| [25-A](fly-fresh-clock/replication/training.jsonl#L51) | 5/2 | 10 | 9 | -1 | 744 | 732 | -12 |
| [25-B](fly-fresh-clock/replication/training.jsonl#L52) | 5/2 | 8 | 3 | -5 | 887 | 894 | 7 |
| [26-A](fly-fresh-clock/replication/training.jsonl#L53) | 6/2 | 17 | 15 | -2 | 841 | 868 | 27 |
| [26-B](fly-fresh-clock/replication/training.jsonl#L54) | 6/2 | 7 | 10 | 3 | 858 | 868 | 10 |
| [27-A](fly-fresh-clock/replication/training.jsonl#L55) | 8/0 | 2 | 8 | 6 | 861 | 842 | -19 |
| [27-B](fly-fresh-clock/replication/training.jsonl#L56) | 8/0 | 0 | 0 | 0 | 892 | 897 | 5 |
| [28-A](fly-fresh-clock/replication/training.jsonl#L57) | 7/1 | 3 | 0 | -3 | 875 | 872 | -3 |
| [28-B](fly-fresh-clock/replication/training.jsonl#L58) | 7/1 | 1 | 22 | 21 | 858 | 838 | -20 |
| [29-A](fly-fresh-clock/replication/training.jsonl#L59) | 6/2 | 11 | 6 | -5 | 822 | 884 | 62 |
| [29-B](fly-fresh-clock/replication/training.jsonl#L60) | 6/2 | 17 | 18 | 1 | 815 | 752 | -63 |
| [30-A](fly-fresh-clock/replication/training.jsonl#L61) | 7/1 | 6 | 11 | 5 | 885 | 879 | -6 |
| [30-B](fly-fresh-clock/replication/training.jsonl#L62) | 7/1 | 9 | 23 | 14 | 775 | 819 | 44 |
| [31-A](fly-fresh-clock/replication/training.jsonl#L63) | 7/2 | 12 | 13 | 1 | 835 | 832 | -3 |
| [31-B](fly-fresh-clock/replication/training.jsonl#L64) | 7/2 | 13 | 14 | 1 | 784 | 820 | 36 |
