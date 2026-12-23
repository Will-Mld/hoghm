package dev.hoghm.idea.core;

import java.awt.Shape;
import java.awt.geom.Path2D;
import java.awt.geom.CubicCurve2D;
import java.awt.geom.Point2D;
import java.awt.geom.Rectangle2D;

public final class Geometry {
    private Geometry() {}
    public static double scale(double viewportWidth,double pictureWidth) {
        if (pictureWidth <= 0 || viewportWidth <= 0) return 1;
        return Math.max(0.6, Math.min(1, viewportWidth / pictureWidth));
    }
    public static double compactScale(double viewportWidth,double viewportHeight,double pictureWidth,double pictureHeight) {
        if(viewportWidth<=0 || viewportHeight<=0 || pictureWidth<=0 || pictureHeight<=0) return 1;
        return Math.max(0.55,Math.min(1,Math.min(viewportWidth/pictureWidth,viewportHeight/pictureHeight)));
    }
    public static Rectangle2D box(Model.Step s,double scale) {
        return new Rectangle2D.Double(s.x()*scale,s.y()*scale,s.w()*scale,s.h()*scale);
    }
    public static CubicCurve2D edge(Model.Step a,Model.Step b,double scale) {
        double x1=(a.x()+a.w())*scale, y1=(a.y()+a.h()/2)*scale;
        double x2=b.x()*scale, y2=(b.y()+b.h()/2)*scale;
        double mid=(x1+x2)/2;
        return new CubicCurve2D.Double(x1,y1,mid,y1,mid,y2,x2,y2);
    }
    public static Shape line(Model.Line line,double scale) {
        var p=line.points(); Path2D path=new Path2D.Double(); if(p.size()<2) return path;
        double x=p.getFirst().x()*scale,y=p.getFirst().y()*scale; path.moveTo(x,y);
        if(p.size()==2) {
            double x2=p.getLast().x()*scale,y2=p.getLast().y()*scale,mid=(x+x2)/2;
            path.curveTo(mid,y,mid,y2,x2,y2); return path;
        }
        for(int i=1;i<p.size()-1;i++) {
            Model.Point before=p.get(i-1), corner=p.get(i), after=p.get(i+1);
            double ax=corner.x()-before.x(),ay=corner.y()-before.y(),bx=after.x()-corner.x(),by=after.y()-corner.y();
            double al=Math.hypot(ax,ay),bl=Math.hypot(bx,by),r=Math.min(10,Math.min(al,bl)/2);
            if(al==0 || bl==0) {path.lineTo(corner.x()*scale,corner.y()*scale);continue;}
            path.lineTo((corner.x()-ax/al*r)*scale,(corner.y()-ay/al*r)*scale);
            path.quadTo(corner.x()*scale,corner.y()*scale,(corner.x()+bx/bl*r)*scale,(corner.y()+by/bl*r)*scale);
        }
        path.lineTo(p.getLast().x()*scale,p.getLast().y()*scale); return path;
    }
    public static Point2D arrowPoint(Model.Step step,double scale) {
        return new Point2D.Double(step.x()*scale,(step.y()+step.h()/2)*scale);
    }
}
