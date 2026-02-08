seqs=["˥˧","˧˥","˩˨","˨˩","˥˩","˧˩","˨˧","˦˧","˧˦","˦˥","˩˧","˧˨"]
canvas=Image.new("L",(800,200),255)
draw=ImageDraw.Draw(canvas)
font=ImageFont.truetype(font_path, 80)
x=10
y=10
for s in seqs:
    draw.text((x,y),s,font=font,fill=0)
    x+=80
plt.figure(figsize=(16,3))
plt.imshow(canvas,cmap='gray')
plt.axis('off')
plt.show()

