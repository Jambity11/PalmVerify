%generate annotation files for images
function [x1, y1] = vecrotate(x, y, mangle);

%for validation images
allFiles = dir('/Users/zhangyingyi/Desktop/palm set v5/*.jpg');

% train = fopen('/Users/zhangyingyi/Desktop/VOC2019/ImageSets/Main/train.txt','wt');
% val = fopen('/Users/zhangyingyi/Desktop/VOC2019/ImageSets/Main/val.txt','wt');
% test = fopen('/Users/zhangyingyi/Desktop/VOC2019/ImageSets/Main/test.txt','wt');
% trainval = fopen('/Users/zhangyingyi/Desktop/VOC2019/ImageSets/Main/trainval.txt','wt');

for index = 1:length(allFiles)
    currentFileName = allFiles(index).name;
    img = imread(['/Users/zhangyingyi/Desktop/palm set v5/' currentFileName]);
    len = size(img, 1);
    wid = size(img, 2);
    
    nameLength = length(currentFileName);
    nameWithoutExt = currentFileName(1:nameLength-4);
    labelData =load(['/Users/zhangyingyi/Desktop/palm set v5/' nameWithoutExt '.mat']);
    labelSlots = labelData.slots;
    
    labelMarks = labelData.marks-0.5; %since in matlab, the upper-left corner is (1,1) and in yolo, its coordinate is (0.5,0.5)
    
    x1 = labelMarks(labelSlots(1),1);
    y1 = labelMarks(labelSlots(1),2);
    x2 = labelMarks(labelSlots(2),1);
    y2 = labelMarks(labelSlots(2),2);
    x3 = labelMarks(labelSlots(3),1);
    y3 = labelMarks(labelSlots(3),2);
    x4 = labelMarks(labelSlots(4),1);
    y4 = labelMarks(labelSlots(4),2);

    isOutOfBoundary = false;

    vec1 = [x2-x1, y2-y1]*[0, -1; 1, 0];
    sideLength1 = norm(vec1);
    vec1 = vec1 / norm(vec1);
    
    x11 = (x1*3/2-x2/2-vec1(1)*sideLength1/4)/wid*500;
    x12 = (x1*3/2-x2/2+vec1(1)*sideLength1/4)/wid*500;
    x13 = (x2*3/2-x1/2-vec1(1)*sideLength1/4)/wid*500;
    x14 = (x2*3/2-x1/2+vec1(1)*sideLength1/4)/wid*500;
    
    xmin1 = min([x11,x12,x13,x14]);
    xmax1 = max([x11,x12,x13,x14]);
    
    y11 = (y1*3/2-y2/2-vec1(2)*sideLength1/4)/len*500;
    y12 = (y1*3/2-y2/2+vec1(2)*sideLength1/4)/len*500;
    y13 = (y2*3/2-y1/2-vec1(2)*sideLength1/4)/len*500;
    y14 = (y2*3/2-y1/2+vec1(2)*sideLength1/4)/len*500;
    
    ymin1 = min([y11,y12,y13,y14]);
    ymax1 = max([y11,y12,y13,y14]);
    
    vec2 = [x4-x3, y4-y3]*[0, -1; 1, 0];
    sideLength2 = norm(vec2);
    vec2 = vec2 / norm(vec2);
    
    x21 = (x3*3/2-x4/2-vec2(1)*sideLength2/4)/wid*500;
    x22 = (x3*3/2-x4/2+vec2(1)*sideLength2/4)/wid*500;
    x23 = (x4*3/2-x3/2-vec2(1)*sideLength2/4)/wid*500;
    x24 = (x4*3/2-x3/2+vec2(1)*sideLength2/4)/wid*500;
    
    xmin2 = min([x21,x22,x23,x24]);
    xmax2 = max([x21,x22,x23,x24]);
    
    y21 = (y3*3/2-y4/2-vec2(2)*sideLength2/4)/len*500;
    y22 = (y3*3/2-y4/2+vec2(2)*sideLength2/4)/len*500;
    y23 = (y4*3/2-y3/2-vec2(2)*sideLength2/4)/len*500;
    y24 = (y4*3/2-y3/2+vec2(2)*sideLength2/4)/len*500;
    
    ymin2 = min([y21,y22,y23,y24]);
    ymax2 = max([y21,y22,y23,y24]);
    
    x5 = (x1+x2)/2;
    y5 = (y1+y2)/2;
    x6 = (x3+x4)/2;
    y6 = (y3+y4)/2;
    
    vec = [x6-x5, y6-y5]*[0, -1; 1, 0];
    sideLength = norm(vec);
    vec = vec / norm(vec);
    
    x31 = (x5*7/4-x6*3/4-vec(1)*sideLength/2)/wid*500;
    x32 = (x5*7/4-x6*3/4-vec(1)*sideLength*3)/wid*500;
    x33 = (x6*7/4-x5*3/4-vec(1)*sideLength/2)/wid*500;
    x34 = (x6*7/4-x5*3/4-vec(1)*sideLength*3)/wid*500;
    
    xmin3 = min([x31,x32,x33,x34]);
    xmax3 = max([x31,x32,x33,x34]);
    
    y31 = (y5*7/4-y6*3/4-vec(2)*sideLength/2)/len*500;
    y32 = (y5*7/4-y6*3/4-vec(2)*sideLength*3)/len*500;
    y33 = (y6*7/4-y5*3/4-vec(2)*sideLength/2)/len*500;
    y34 = (y6*7/4-y5*3/4-vec(2)*sideLength*3)/len*500;
    
    ymin3 = min([y31,y32,y33,y34]);
    ymax3 = max([y31,y32,y33,y34]);
    
    if xmin1<0 || xmin1>500 || xmin2<0 || xmin2>500 || xmin3<0 || xmin3>500 || ymin1<0 || ymin1>500 || ymin2<0 || ymin2>500 || ymin3<0 || ymin3>500 || xmax1<0 || xmax1>500 || xmax2<0 || xmax2>500 || xmax3<0 || xmax3>500 || ymax1<0 || ymax1>500 || ymax2<0 || ymax2>500 || ymax3<0 || ymax3>500
        isOutOfBoundary = true;
    end
    
    if isOutOfBoundary == true
        continue;
    end
    
    %Resize image
    img = imresize(img, [500, 500], 'bilinear');
    imwrite(img,['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/JPEGImages/',currentFileName],'Quality',100);
    
    %Generate annotation
    labelFile = fopen(['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/Annotations/' nameWithoutExt '.xml'],'wt');
    fprintf(labelFile,'<annotation>\n\t<folder>VOC2019</folder>\n\t<filename>');
    fprintf(labelFile,'%s',nameWithoutExt);
    fprintf(labelFile,'.jpg</filename>\n\t<source>\n\t\t<database>The Palm Set in Voc Version</database>');
    fprintf(labelFile,'\n\t\t<annotation>VOC2019</annotation>\n\t\t<image>flickr</image>');
    fprintf(labelFile,'\n\t\t<flickrid>NULL</flickrid>\n\t</source>\n\t<size>');
    fprintf(labelFile,'\n\t\t<width>500</width>\n\t\t<height>500</height>\n\t\t<depth>3</depth>');
    fprintf(labelFile,'\n\t</size>\n\t<segmented>0</segmented>');
    
    fprintf(labelFile,'\n\t<object>\n\t\t<name>fingergap</name>');
    fprintf(labelFile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
    fprintf(labelFile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
    fprintf(labelFile,'%d',round(xmin1));
    fprintf(labelFile,'</xmin>\n\t\t\t<ymin>');
    fprintf(labelFile,'%d',round(ymin1));
    fprintf(labelFile,'</ymin>\n\t\t\t<xmax>');
    fprintf(labelFile,'%d',round(xmax1));
    fprintf(labelFile,'</xmax>\n\t\t\t<ymax>');
    fprintf(labelFile,'%d',round(ymax1));
    fprintf(labelFile,'</ymax>\n\t\t</bndbox>\n\t</object>');
    
    fprintf(labelFile,'\n\t<object>\n\t\t<name>fingergap</name>');
    fprintf(labelFile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
    fprintf(labelFile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
    fprintf(labelFile,'%d',round(xmin2));
    fprintf(labelFile,'</xmin>\n\t\t\t<ymin>');
    fprintf(labelFile,'%d',round(ymin2));
    fprintf(labelFile,'</ymin>\n\t\t\t<xmax>');
    fprintf(labelFile,'%d',round(xmax2));
    fprintf(labelFile,'</xmax>\n\t\t\t<ymax>');
    fprintf(labelFile,'%d',round(ymax2));
    fprintf(labelFile,'</ymax>\n\t\t</bndbox>\n\t</object>');
    
    fprintf(labelFile,'\n\t<object>\n\t\t<name>palmcenter</name>');
    fprintf(labelFile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
    fprintf(labelFile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
    fprintf(labelFile,'%d',round(xmin3));
    fprintf(labelFile,'</xmin>\n\t\t\t<ymin>');
    fprintf(labelFile,'%d',round(ymin3));
    fprintf(labelFile,'</ymin>\n\t\t\t<xmax>');
    fprintf(labelFile,'%d',round(xmax3));
    fprintf(labelFile,'</xmax>\n\t\t\t<ymax>');
    fprintf(labelFile,'%d',round(ymax3));
    fprintf(labelFile,'</ymax>\n\t\t</bndbox>\n\t</object>');
    
    fprintf(labelFile,'\n</annotation>');
    fclose(labelFile);
    labelFile2 = fopen(['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/labels/' nameWithoutExt '.txt'],'wt');
    fprintf(labelFile2,'%d ', 0);
    fprintf(labelFile2,'%f %f ', (xmin1+xmax1)/2/500, (ymin1+ymax1)/2/500);
    fprintf(labelFile2,'%f %f\n', xmax1-xmin1, ymax1-ymin1);
    fprintf(labelFile2,'%d ', 0);
    fprintf(labelFile2,'%f %f ', (xmin2+xmax2)/2/500, (ymin2+ymax2)/2/500);
    fprintf(labelFile2,'%f %f\n', xmax2-xmin2, ymax2-ymin2);
    fprintf(labelFile2,'%d ', 1);
    fprintf(labelFile2,'%f %f ', (xmin3+xmax3)/2/500, (ymin3+ymax3)/2/500);
    fprintf(labelFile2,'%f %f\n', xmax3-xmin3, ymax3-ymin3);
    fclose(labelFile2);
    
%     if index<=1280
%         fprintf(train,'%s\n',nameWithoutExt);
%         fprintf(trainval,'%s\n',nameWithoutExt);
%     elseif index<=1440
%         fprintf(val,'%s\n',nameWithoutExt);
%         fprintf(trainval,'%s\n',nameWithoutExt);
%     else
%         fprintf(test,'%s\n',nameWithoutExt);
%     end
    
    %%Rotate images and annotation
    x11_central = x11-250;
    x12_central = x12-250;
    x13_central = x13-250;
    x14_central = x14-250;
    y11_central = y11-250;
    y12_central = y12-250;
    y13_central = y13-250;
    y14_central = y14-250;
    x21_central = x21-250;
    x22_central = x22-250;
    x23_central = x23-250;
    x24_central = x24-250;
    y21_central = y21-250;
    y22_central = y22-250;
    y23_central = y23-250;
    y24_central = y24-250;
    x31_central = x31-250;
    x32_central = x32-250;
    x33_central = x33-250;
    x34_central = x34-250;
    y31_central = y31-250;
    y32_central = y32-250;
    y33_central = y33-250;
    y34_central = y34-250;

    for j = 1:23
        newname = [nameWithoutExt,'_rotate',num2str(j, '%02i')];
        temp_im = imrotate(img, 15*j, 'bilinear', 'loose');
        
        [mEdge,w,d] = size(temp_im);
        
        [x, y] = vecrotate(x11_central, y11_central, 15*j);
        x11_rotate = x + mEdge/2;
        y11_rotate = y + mEdge/2;
        [x, y] = vecrotate(x12_central, y12_central, 15*j);
        x12_rotate = x + mEdge/2;
        y12_rotate = y + mEdge/2;
        [x, y] = vecrotate(x13_central, y13_central, 15*j);
        x13_rotate = x + mEdge/2;
        y13_rotate = y + mEdge/2;
        [x, y] = vecrotate(x14_central, y14_central, 15*j);
        x14_rotate = x + mEdge/2;
        y14_rotate = y + mEdge/2;
        [x, y] = vecrotate(x21_central, y21_central, 15*j);
        x21_rotate = x + mEdge/2;
        y21_rotate = y + mEdge/2;
        [x, y] = vecrotate(x22_central, y22_central, 15*j);
        x22_rotate = x + mEdge/2;
        y22_rotate = y + mEdge/2;
        [x, y] = vecrotate(x23_central, y23_central, 15*j);
        x23_rotate = x + mEdge/2;
        y23_rotate = y + mEdge/2;
        [x, y] = vecrotate(x24_central, y24_central, 15*j);
        x24_rotate = x + mEdge/2;
        y24_rotate = y + mEdge/2;
        [x, y] = vecrotate(x31_central, y31_central, 15*j);
        x31_rotate = x + mEdge/2;
        y31_rotate = y + mEdge/2;
        [x, y] = vecrotate(x32_central, y32_central, 15*j);
        x32_rotate = x + mEdge/2;
        y32_rotate = y + mEdge/2;
        [x, y] = vecrotate(x33_central, y33_central, 15*j);
        x33_rotate = x + mEdge/2;
        y33_rotate = y + mEdge/2;
        [x, y] = vecrotate(x34_central, y34_central, 15*j);
        x34_rotate = x + mEdge/2;
        y34_rotate = y + mEdge/2;
        
        xmin1_rotate = min([x11_rotate,x12_rotate,x13_rotate,x14_rotate]);
        xmax1_rotate = max([x11_rotate,x12_rotate,x13_rotate,x14_rotate]);
        ymin1_rotate = min([y11_rotate,y12_rotate,y13_rotate,y14_rotate]);
        ymax1_rotate = max([y11_rotate,y12_rotate,y13_rotate,y14_rotate]);
        xmin2_rotate = min([x21_rotate,x22_rotate,x23_rotate,x24_rotate]);
        xmax2_rotate = max([x21_rotate,x22_rotate,x23_rotate,x24_rotate]);
        ymin2_rotate = min([y21_rotate,y22_rotate,y23_rotate,y24_rotate]);
        ymax2_rotate = max([y21_rotate,y22_rotate,y23_rotate,y24_rotate]);
        xmin3_rotate = min([x31_rotate,x32_rotate,x33_rotate,x34_rotate]);
        xmax3_rotate = max([x31_rotate,x32_rotate,x33_rotate,x34_rotate]);
        ymin3_rotate = min([y31_rotate,y32_rotate,y33_rotate,y34_rotate]);
        ymax3_rotate = max([y31_rotate,y32_rotate,y33_rotate,y34_rotate]);
        
        imwrite(imresize(temp_im,[500,500],'bilinear'),['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/JPEGImages/',newname,'.jpg'],'Quality',100);
        mfile = fopen(['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/Annotations/',newname,'.xml'],'wt');
        fprintf(mfile,'<annotation>\n\t<folder>VOC2019</folder>\n\t<filename>');
        fprintf(mfile,'%s',newname);
        fprintf(mfile,'.jpg</filename>\n\t<source>\n\t\t<database>The Palm Set in Voc Version</database>');
        fprintf(mfile,'\n\t\t<annotation>VOC2019</annotation>\n\t\t<image>flickr</image>');
        fprintf(mfile,'\n\t\t<flickrid>NULL</flickrid>\n\t</source>\n\t<size>');
        fprintf(mfile,'\n\t\t<width>500</width>\n\t\t<height>500</height>\n\t\t<depth>3</depth>');
        fprintf(mfile,'\n\t</size>\n\t<segmented>0</segmented>');
        
        fprintf(mfile,'\n\t<object>\n\t\t<name>fingergap</name>');
        fprintf(mfile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
        fprintf(mfile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
        fprintf(mfile,'%d',round(xmin1_rotate/mEdge*500));
        fprintf(mfile,'</xmin>\n\t\t\t<ymin>');
        fprintf(mfile,'%d',round(ymin1_rotate/mEdge*500));
        fprintf(mfile,'</ymin>\n\t\t\t<xmax>');
        fprintf(mfile,'%d',round(xmax1_rotate/mEdge*500));
        fprintf(mfile,'</xmax>\n\t\t\t<ymax>');
        fprintf(mfile,'%d',round(ymax1_rotate/mEdge*500));
        fprintf(mfile,'</ymax>\n\t\t</bndbox>\n\t</object>');
    
        fprintf(mfile,'\n\t<object>\n\t\t<name>fingergap</name>');
        fprintf(mfile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
        fprintf(mfile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
        fprintf(mfile,'%d',round(xmin2_rotate/mEdge*500));
        fprintf(mfile,'</xmin>\n\t\t\t<ymin>');
        fprintf(mfile,'%d',round(ymin2_rotate/mEdge*500));
        fprintf(mfile,'</ymin>\n\t\t\t<xmax>');
        fprintf(mfile,'%d',round(xmax2_rotate/mEdge*500));
        fprintf(mfile,'</xmax>\n\t\t\t<ymax>');
        fprintf(mfile,'%d',round(ymax2_rotate/mEdge*500));
        fprintf(mfile,'</ymax>\n\t\t</bndbox>\n\t</object>');
    
        fprintf(mfile,'\n\t<object>\n\t\t<name>palmcenter</name>');
        fprintf(mfile,'\n\t\t<pose>Unspecified</pose>\n\t\t<truncated>0</truncated>\n\t\t<difficult>0</difficult>');
        fprintf(mfile,'\n\t\t<bndbox>\n\t\t\t<xmin>');
        fprintf(mfile,'%d',round(xmin3_rotate/mEdge*500));
        fprintf(mfile,'</xmin>\n\t\t\t<ymin>');
        fprintf(mfile,'%d',round(ymin3_rotate/mEdge*500));
        fprintf(mfile,'</ymin>\n\t\t\t<xmax>');
        fprintf(mfile,'%d',round(xmax3_rotate/mEdge*500));
        fprintf(mfile,'</xmax>\n\t\t\t<ymax>');
        fprintf(mfile,'%d',round(ymax3_rotate/mEdge*500));
        fprintf(mfile,'</ymax>\n\t\t</bndbox>\n\t</object>');
        
        fprintf(mfile,'\n</annotation>');
        fclose(mfile);
        mfile2 = fopen(['/Volumes/White Box/科研/掌纹/final/期刊/VOCdevkit/VOC2019/labels/',newname,'.txt'],'wt');
        fprintf(mfile2,'%d ', 0);
        fprintf(mfile2,'%f %f ', (xmin1_rotate+xmax1_rotate)/2/mEdge, (ymin1_rotate+ymax1_rotate)/2/mEdge);
        fprintf(mfile2,'%f %f\n', xmax1_rotate-xmin1_rotate, ymax1_rotate-ymin1_rotate);
        fprintf(mfile2,'%d ', 0);
        fprintf(mfile2,'%f %f ', (xmin2_rotate+xmax2_rotate)/2/mEdge, (ymin2_rotate+ymax2_rotate)/2/mEdge);
        fprintf(mfile2,'%f %f\n', xmax2_rotate-xmin2_rotate, ymax2_rotate-ymin2_rotate);
        fprintf(mfile2,'%d ', 1);
        fprintf(mfile2,'%f %f ', (xmin3_rotate+xmax3_rotate)/2/mEdge, (ymin3_rotate+ymax3_rotate)/2/mEdge);
        fprintf(mfile2,'%f %f\n', xmax3_rotate-xmin3_rotate, ymax3_rotate-ymin3_rotate);
        fclose(mfile2);
        
%         if index<=1280
%             fprintf(train,'%s\n',newname);
%             fprintf(trainval,'%s\n',newname);
%         elseif index<=1440
%             fprintf(val,'%s\n',newname);
%             fprintf(trainval,'%s\n',newname);
%         else
%             fprintf(test,'%s\n',newname);
%         end
    end
    fprintf("%d\n",index)
end

% fclose(train);
% fclose(val);
% fclose(test);
% fclose(trainval);

function [x1, y1] = vecrotate(x, y, mangle)
    radians = mangle / 180 * pi;
    x1 = x*cos(radians) + y*sin(radians);
    y1 = -x*sin(radians) + y*cos(radians);