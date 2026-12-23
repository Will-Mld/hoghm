package dev.hoghm.idea;

/** What the pages need from the panel around them. */
interface Front {
    String HOGHM="hoghm", WORKFLOWS="workflows", LIBRARY="library";

    /** The line for what is being done now. */
    HoghmNotice notice();
    void page(String name);
    void openFile(String path);
    /** False: an older Hoghm is set in the settings; then what it can't do isn't offered. */
    boolean modern();
    void chooseDemo();
    void planWork();
    void talkWith(String helper);
}
