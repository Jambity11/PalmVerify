function [x1, y1] = vecrotate(x, y, mangle);

clear;
dirs = dir('/Users/zhangyingyi/Desktop/iitd tmp/*.jpg');

for index = 1:size(dirs)
%     origin = imread(['/Users/zhangyingyi/Desktop/temp/' dirs(index).name]);
    origin = imread(['/Users/zhangyingyi/Desktop/iitd tmp/' dirs(index).name]);
    len = size(origin, 1);
    wid = size(origin, 2);
    edge =  max(len,wid);
    
    img = origin;
    if wid>len
        img(len+1:wid,:,:)=255;
    else
        img(:,wid+1:len,:)=255;
    end
    
    name = dirs(index).name(1:end-4);
    labelData = load(['/Users/zhangyingyi/Desktop/iitd tmp/'  name '.mat']);
    labelSlots = labelData.slots;
    
    labelMarks = labelData.marks-0.5; %since in matlab, the upper-left corner is (1,1) and in yolo, its coordinate is (0.5,0.5)
    
    x1 = labelMarks(labelSlots(1),1) - edge/2;
    y1 = labelMarks(labelSlots(1),2) - edge/2;
    x2 = labelMarks(labelSlots(2),1) - edge/2;
    y2 = labelMarks(labelSlots(2),2) - edge/2;
    x3 = labelMarks(labelSlots(3),1) - edge/2;
    y3 = labelMarks(labelSlots(3),2) - edge/2;
    x4 = labelMarks(labelSlots(4),1) - edge/2;
    y4 = labelMarks(labelSlots(4),2) - edge/2;
    
    x5 = (x1+x2)/2;
    y5 = (y1+y2)/2;
    x6 = (x3+x4)/2;
    y6 = (y3+y4)/2;
    
    vec = [x6-x5, y6-y5];
    sideLen = norm(vec);
    vec = vec / sideLen;
    
    if vec(2)<0
        angle = acosd(-vec(1))-180;
    else
        angle = abs(acosd(-vec(1))-180);
    end
    
    temp = imrotate(img, angle, 'bilinear', 'loose');
    mEdge = size(temp,1);
    
    [x5, y5] = vecrotate(x5, y5, angle);
    [x6, y6] = vecrotate(x6, y6, angle);
    
    x5 = x5 + mEdge/2;
    y5 = y5 + mEdge/2;
    x6 = x6 + mEdge/2;
    y6 = y6 + mEdge/2;
    
    % Get the cordinate of origin point
    x0 = (x5+x6)/2;
    y0 = (y5+y6)/2;
    
    ROI = imcrop(temp,[x0-sideLen*5/4 y0+sideLen/2 sideLen*5/2 sideLen*5/2 ]);
    
    newname = [name,'_ROI'];
    
%     ROI = imresize(ROI, [224, 224], 'bilinear');
    imwrite(ROI,['/Users/zhangyingyi/Desktop/iitd tmp/',newname,'.jpeg'],'Quality',100);
end

function [x1, y1] = vecrotate(x, y, mangle)
    radians = mangle / 180 * pi;
    x1 = x*cos(radians) + y*sin(radians);
    y1 = -x*sin(radians) + y*cos(radians);
