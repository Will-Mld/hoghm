package dev.hoghm.idea.core;

import java.util.Objects;

/** List refreshes and user actions have independent error lifetimes. */
public final class Errors {
    private String listing="",action="",selected;
    public synchronized void listFailed(String value){listing=Objects.toString(value,"");}
    public synchronized void listSucceeded(){listing="";}
    public synchronized void actionFailed(String value){action=Objects.toString(value,"");}
    public synchronized void actionSucceeded(){action="";}
    public synchronized void initializeSelection(String run){selected=run;}
    public synchronized void select(String run){if(!Objects.equals(selected,run)){selected=run;action="";}}
    public synchronized String display(){return action.isEmpty()?listing:action;}
}

