from picframe import viewer_display



# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class ViewerDisplay(viewer_display.ViewerDisplay):

    def get_matting_images(self):
        if self.__mat_images and self.__mat_images_tol > 0:
            return self.__mat_images_tol
        elif self.__mat_images:  # all images, tolerance is -1 or 0
            return 0
        else:
            return 1
